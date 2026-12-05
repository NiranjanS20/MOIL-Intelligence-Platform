"""
Real-Socket Floor Experiment & Interleaved A/B Middleware Comparison:
Spawns real Uvicorn TCP socket servers on localhost for each cumulative layer:
  1. Bare ASGI app
  2. Bare FastAPI route
  3. + CORSMiddleware
  4. + GZipMiddleware
  5. + Timing (BaseHTTPMiddleware)
  6. + Auth Dependency (require_role) with BaseHTTPMiddleware
  7. + Auth Dependency (require_role) with PureASGITimingMiddleware

Then runs 5 interleaved A/B rounds (Variant A = BaseHTTP+Auth vs Variant B = PureASGI+Auth)
over real persistent HTTP keep-alive sockets (N=200 requests/round, 1000 total per variant),
and reports medians and spread (min, max, IQR, stdev).
"""

import sys
import os
import time
import statistics
import subprocess
import httpx

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))
from app.core.security import generate_demo_token

SERVER_CODE = '''
import sys, os, time
sys.path.insert(0, os.path.abspath("backend"))
from fastapi import FastAPI, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from app.api.v1.deps import require_role

layer = sys.argv[1]
port = int(sys.argv[2])

async def bare_asgi(scope, receive, send):
    if scope["type"] == "http":
        body = b'{"status":"ok"}'
        await send({
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        })
        await send({"type": "http.response.body", "body": body})

class PureASGITiming:
    def __init__(self, app):
        self.app = app
    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        t0 = time.perf_counter()
        async def send_wrapper(msg):
            if msg["type"] == "http.response.start":
                ms = (time.perf_counter() - t0) * 1000
                hdrs = list(msg.get("headers", []))
                hdrs.append((b"x-response-time-ms", f"{ms:.1f}".encode()))
                msg["headers"] = hdrs
            await send(msg)
        await self.app(scope, receive, send_wrapper)

def make_app(mode: str):
    if mode == "bare_asgi":
        return bare_asgi
    app = FastAPI()
    if mode in ("cors", "gzip", "basehttp_timing", "basehttp_auth", "pure_asgi_auth"):
        app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    if mode in ("gzip", "basehttp_timing", "basehttp_auth", "pure_asgi_auth"):
        app.add_middleware(GZipMiddleware, minimum_size=1000)
    if mode in ("basehttp_timing", "basehttp_auth"):
        @app.middleware("http")
        async def timing_mw(request: Request, call_next):
            t0 = time.perf_counter()
            resp = await call_next(request)
            resp.headers["X-Response-Time-Ms"] = f"{(time.perf_counter()-t0)*1000:.1f}"
            return resp
    if mode == "pure_asgi_auth":
        app.add_middleware(PureASGITiming)

    if mode in ("basehttp_auth", "pure_asgi_auth"):
        @app.get("/bench")
        def bench(user: dict = Depends(require_role(["admin", "site_manager"]))):
            return {"status": "ok"}
    else:
        @app.get("/bench")
        def bench():
            return {"status": "ok"}
    return app

import uvicorn
uvicorn.run(make_app(layer), host="127.0.0.1", port=port, log_level="error", access_log=False)
'''


def wait_ready(port: int):
    for _ in range(50):
        try:
            r = httpx.get(f"http://127.0.0.1:{port}/bench", timeout=0.5)
            return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError(f"Server on port {port} failed to start")


def bench_port(port: int, headers: dict, n: int = 200):
    latencies = []
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=5.0) as client:
        for _ in range(25):  # warmup
            client.get("/bench", headers=headers)
        for _ in range(n):
            t0 = time.perf_counter()
            r = client.get("/bench", headers=headers)
            t1 = time.perf_counter()
            assert r.status_code == 200, f"Port {port} returned {r.status_code}: {r.text}"
            latencies.append((t1 - t0) * 1000)
    latencies.sort()
    return {
        "n": n,
        "mean": statistics.mean(latencies),
        "p50": statistics.median(latencies),
        "p95": latencies[int(0.95 * (len(latencies) - 1))],
        "p99": latencies[int(0.99 * (len(latencies) - 1))],
        "min": latencies[0],
        "max": latencies[-1],
    }


def main():
    tmp_script = os.path.join("scripts", "_floor_srv_tmp.py")
    with open(tmp_script, "w") as f:
        f.write(SERVER_CODE)

    token = generate_demo_token("admin", "Admin User")
    auth_headers = {"Authorization": f"Bearer {token}"}

    layers = [
        ("bare_asgi", "1. Bare ASGI (TCP Socket)", 8021, {}),
        ("bare_fastapi", "2. Bare FastAPI Route", 8022, {}),
        ("cors", "3. + CORSMiddleware", 8023, {}),
        ("gzip", "4. + GZipMiddleware", 8024, {}),
        ("basehttp_timing", "5. + Timing (BaseHTTPMiddleware)", 8025, {}),
        ("basehttp_auth", "6. + Auth Dep (with BaseHTTP)", 8026, auth_headers),
        ("pure_asgi_auth", "7. + Auth Dep (with Pure ASGI)", 8027, auth_headers),
    ]

    procs = []
    try:
        for mode, label, port, hdrs in layers:
            p = subprocess.Popen([sys.executable, tmp_script, mode, str(port)])
            procs.append((mode, label, port, hdrs, p))
        for _, _, port, _, _ in procs:
            wait_ready(port)

        print("=" * 95)
        print("REAL-SOCKET FLOOR EXPERIMENT (Uvicorn HTTP/1.1 Keep-Alive, N=200 per layer)")
        print("=" * 95)
        prev_p50 = 0.0
        for mode, label, port, hdrs, _ in procs:
            res = bench_port(port, hdrs, n=200)
            delta = res["p50"] - prev_p50 if mode != "pure_asgi_auth" else res["p50"] - prev_p50
            print(f"{label:<35} | N={res['n']} | p50={res['p50']:.3f}ms | p95={res['p95']:.3f}ms | mean={res['mean']:.3f}ms | delta_p50={delta:+.3f}ms")
            if mode != "basehttp_auth":
                prev_p50 = res["p50"]

        print("\n" + "=" * 95)
        print("INTERLEAVED A/B TEST: BaseHTTP+Auth (A) vs PureASGI+Auth (B) - 5 Rounds x N=200")
        print("=" * 95)
        a_p50s, b_p50s = [], []
        a_p95s, b_p95s = [], []
        for rnd in range(1, 6):
            # Alternate order (AB, BA, AB, BA, AB) to cancel CPU frequency drift
            if rnd % 2 == 1:
                ra = bench_port(8026, auth_headers, n=200)
                rb = bench_port(8027, auth_headers, n=200)
                order = "A->B"
            else:
                rb = bench_port(8027, auth_headers, n=200)
                ra = bench_port(8026, auth_headers, n=200)
                order = "B->A"
            a_p50s.append(ra["p50"])
            b_p50s.append(rb["p50"])
            a_p95s.append(ra["p95"])
            b_p95s.append(rb["p95"])
            print(
                f"Round {rnd} ({order}) | BaseHTTP p50={ra['p50']:.3f}ms p95={ra['p95']:.3f}ms "
                f"| PureASGI p50={rb['p50']:.3f}ms p95={rb['p95']:.3f}ms "
                f"| Diff p50={ra['p50']-rb['p50']:+.3f}ms p95={ra['p95']-rb['p95']:+.3f}ms"
            )

        med_a50, med_b50 = statistics.median(a_p50s), statistics.median(b_p50s)
        med_a95, med_b95 = statistics.median(a_p95s), statistics.median(b_p95s)
        print("-" * 95)
        print(f"BaseHTTP+Auth  | Median p50={med_a50:.3f}ms (range {min(a_p50s):.3f}-{max(a_p50s):.3f}) | Median p95={med_a95:.3f}ms (range {min(a_p95s):.3f}-{max(a_p95s):.3f})")
        print(f"PureASGI+Auth  | Median p50={med_b50:.3f}ms (range {min(b_p50s):.3f}-{max(b_p50s):.3f}) | Median p95={med_b95:.3f}ms (range {min(b_p95s):.3f}-{max(b_p95s):.3f})")
        pct50 = ((med_a50 - med_b50) / med_a50) * 100
        pct95 = ((med_a95 - med_b95) / med_a95) * 100
        print(f"Interleaved Median Savings: p50={med_a50-med_b50:+.3f}ms ({pct50:+.1f}%) | p95={med_a95-med_b95:+.3f}ms ({pct95:+.1f}%)")
        print("=" * 95)

    finally:
        for _, _, _, _, p in procs:
            p.terminate()
        for _, _, _, _, p in procs:
            p.wait(timeout=3)
        if os.path.exists(tmp_script):
            os.remove(tmp_script)


if __name__ == "__main__":
    main()
