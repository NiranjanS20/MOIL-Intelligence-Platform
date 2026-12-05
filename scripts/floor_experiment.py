"""
Floor Experiment: Cumulative per-layer latency cost measurement.
Measures:
1. Bare ASGI callable
2. Bare FastAPI route
3. + CORS Middleware
4. + GZip Middleware
5. + Timing Middleware (BaseHTTPMiddleware from app.main)
6. + Auth Dependency (require_role with valid JWT)
7. Alternative: Pure ASGI Timing Middleware (without BaseHTTPMiddleware) + Auth
"""

import asyncio
import time
import statistics
import sys
import os

# Ensure backend modules are on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

import httpx
from fastapi import FastAPI, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from app.core.security import generate_demo_token
from app.api.v1.deps import require_role

# 1. Bare ASGI
async def bare_asgi_app(scope, receive, send):
    if scope["type"] == "http":
        body = b'{"status":"ok"}'
        await send({
            "type": "http.response.start",
            "status": 200,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("latin1")),
            ],
        })
        await send({
            "type": "http.response.body",
            "body": body,
        })

# 2. Bare FastAPI
app_bare_fastapi = FastAPI()
@app_bare_fastapi.get("/bench")
def bare_route():
    return {"status": "ok"}

# 3. + CORS
app_cors = FastAPI()
app_cors.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
@app_cors.get("/bench")
def cors_route():
    return {"status": "ok"}

# 4. + GZip
app_gzip = FastAPI()
app_gzip.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app_gzip.add_middleware(GZipMiddleware, minimum_size=1000)
@app_gzip.get("/bench")
def gzip_route():
    return {"status": "ok"}

# 5. + Timing (BaseHTTPMiddleware)
app_timing_basehttp = FastAPI()
app_timing_basehttp.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app_timing_basehttp.add_middleware(GZipMiddleware, minimum_size=1000)

@app_timing_basehttp.middleware("http")
async def timing_middleware_basehttp(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start) * 1000
    response.headers["X-Response-Time-Ms"] = f"{duration_ms:.1f}"
    return response

@app_timing_basehttp.get("/bench")
def timing_basehttp_route():
    return {"status": "ok"}

# 6. + Auth Dependency
app_auth = FastAPI()
app_auth.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app_auth.add_middleware(GZipMiddleware, minimum_size=1000)

@app_auth.middleware("http")
async def timing_middleware_auth(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start) * 1000
    response.headers["X-Response-Time-Ms"] = f"{duration_ms:.1f}"
    return response

@app_auth.get("/bench")
def auth_route(user: dict = Depends(require_role(["admin", "site_manager"]))):
    return {"status": "ok", "user": user.get("sub")}

# 7. Pure ASGI Timing Middleware (Alternative to BaseHTTPMiddleware)
class PureASGITimingMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = time.perf_counter()

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                duration_ms = (time.perf_counter() - start) * 1000
                headers = list(message.get("headers", []))
                headers.append((b"x-response-time-ms", f"{duration_ms:.2f}".encode("latin1")))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_wrapper)

app_pure_asgi = FastAPI()
app_pure_asgi.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app_pure_asgi.add_middleware(GZipMiddleware, minimum_size=1000)
# Wrap with pure ASGI timing middleware
app_pure_asgi_wrapped = PureASGITimingMiddleware(app_pure_asgi)

@app_pure_asgi.get("/bench")
def pure_asgi_route(user: dict = Depends(require_role(["admin", "site_manager"]))):
    return {"status": "ok", "user": user.get("sub")}


async def benchmark_app(app_target, name: str, headers: dict = None, path: str = "/bench", iterations: int = 200):
    transport = httpx.ASGITransport(app=app_target)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Warmup
        for _ in range(20):
            await client.get(path, headers=headers or {})

        timings = []
        for _ in range(iterations):
            t0 = time.perf_counter()
            resp = await client.get(path, headers=headers or {})
            t1 = time.perf_counter()
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            timings.append((t1 - t0) * 1000)

    timings.sort()
    p50 = statistics.median(timings)
    p95 = timings[int(0.95 * len(timings))]
    p99 = timings[int(0.99 * len(timings))]
    mean = statistics.mean(timings)
    stdev = statistics.stdev(timings)
    return {
        "name": name,
        "mean_ms": mean,
        "p50_ms": p50,
        "p95_ms": p95,
        "p99_ms": p99,
        "std_ms": stdev
    }

async def main():
    print("=" * 70)
    print("FLOOR EXPERIMENT: CUMULATIVE PER-LAYER LATENCY COST")
    print("=" * 70)

    token = generate_demo_token("admin", "Admin User")
    auth_headers = {"Authorization": f"Bearer {token}"}

    layers = [
        (bare_asgi_app, "1. Bare ASGI", None, "/"),
        (app_bare_fastapi, "2. Bare FastAPI route", None, "/bench"),
        (app_cors, "3. + CORS Middleware", None, "/bench"),
        (app_gzip, "4. + GZip Middleware", None, "/bench"),
        (app_timing_basehttp, "5. + Timing (BaseHTTPMiddleware)", None, "/bench"),
        (app_auth, "6. + Auth Dependency (with BaseHTTP)", auth_headers, "/bench"),
        (app_pure_asgi_wrapped, "7. + Pure ASGI Timing + Auth", auth_headers, "/bench"),
    ]

    results = []
    for app_target, name, hdrs, path in layers:
        res = await benchmark_app(app_target, name, hdrs, path)
        results.append(res)
        print(f"{res['name']:<38} | Mean: {res['mean_ms']:.4f}ms | p50: {res['p50_ms']:.4f}ms | p95: {res['p95_ms']:.4f}ms")

    print("\n" + "=" * 70)
    print("INCREMENTAL DELTA BREAKDOWN (MEAN):")
    print("=" * 70)
    prev = 0.0
    for r in results[:6]:
        delta = r["mean_ms"] - prev
        print(f"{r['name']:<38} | Cumulative: {r['mean_ms']:.4f}ms | Delta: +{delta:.4f}ms")
        prev = r["mean_ms"]

    basehttp_cost = results[4]["mean_ms"] - results[3]["mean_ms"]
    pure_asgi_auth_cost = results[6]["mean_ms"]
    basehttp_auth_cost = results[5]["mean_ms"]
    diff = basehttp_auth_cost - pure_asgi_auth_cost
    print("\n" + "=" * 70)
    print(f"BaseHTTPMiddleware Timing Cost alone: +{basehttp_cost:.4f}ms")
    print(f"Total with BaseHTTP Timing + Auth:   {basehttp_auth_cost:.4f}ms")
    print(f"Total with Pure ASGI Timing + Auth:  {pure_asgi_auth_cost:.4f}ms")
    print(f"Pure ASGI Timing Savings:             {diff:.4f}ms ({(diff/basehttp_auth_cost)*100:.1f}% reduction)")
    print("=" * 70)

if __name__ == "__main__":
    asyncio.run(main())

