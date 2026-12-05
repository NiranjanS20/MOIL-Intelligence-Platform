"""
Reconcile the bare Real-Socket Floor (~2.74ms) vs Phase 0 measured /health (6.1ms) and /workspace (9.5ms).
Measures against:
1. Live backend on port 8000 (which runs with uvicorn default access_log=True and [TIMING] print())
2. A silent uvicorn instance (access_log=False, no print) running the EXACT app.main:app routes (/health, /workspace)
3. The floor route (no print, no access_log, tiny 15B JSON, no GZip)
"""
import sys
import os
import time
import statistics
import subprocess
import httpx

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

SILENT_APP_SRV = '''
import sys, os
sys.path.insert(0, os.path.abspath("."))
import builtins
_orig_print = builtins.print
# Suppress [TIMING] print stdout overhead only to measure stdout/access_log effect
def quiet_print(*a, **kw):
    if a and isinstance(a[0], str) and a[0].startswith("[TIMING]"):
        return
    return _orig_print(*a, **kw)
builtins.print = quiet_print

from app.main import app
import uvicorn
uvicorn.run(app, host="127.0.0.1", port=8035, log_level="error", access_log=False)
'''


def wait_up(port: int):
    for _ in range(80):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/api/v1/health", timeout=0.5).status_code == 200:
                return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError(f"Port {port} failed")


def bench(url: str, headers: dict, n: int = 100):
    lats = []
    with httpx.Client(timeout=5.0) as client:
        for _ in range(20):
            client.get(url, headers=headers)
        for _ in range(n):
            t0 = time.perf_counter()
            r = client.get(url, headers=headers)
            t1 = time.perf_counter()
            assert r.status_code == 200, f"{url} -> {r.status_code}"
            lats.append((t1 - t0) * 1000)
    lats.sort()
    return statistics.median(lats), lats[int(0.95 * (len(lats) - 1))], len(r.content)


def main():
    tok = httpx.post("http://127.0.0.1:8000/api/v1/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
    hdrs = {"Authorization": f"Bearer {tok}"}

    tmp = os.path.abspath("scripts/_silent_srv_tmp.py")
    with open(tmp, "w") as f:
        f.write(SILENT_APP_SRV)
    p = subprocess.Popen([sys.executable, tmp], cwd=os.path.abspath("backend"))
    try:
        wait_up(8035)
        h_live_50, h_live_95, h_sz = bench("http://127.0.0.1:8000/api/v1/health", {})
        w_live_50, w_live_95, w_sz = bench("http://127.0.0.1:8000/api/v1/mines/dongri-buzurg/workspace", hdrs)

        h_sil_50, h_sil_95, _ = bench("http://127.0.0.1:8035/api/v1/health", {})
        w_sil_50, w_sil_95, _ = bench("http://127.0.0.1:8035/api/v1/mines/dongri-buzurg/workspace", hdrs)

        print("=" * 90)
        print("FLOOR RECONCILIATION (N=100, Real Uvicorn HTTP/1.1 Keep-Alive)")
        print("=" * 90)
        print(f"Real-app /health    WITH access_log + [TIMING] print : p50={h_live_50:.3f}ms | p95={h_live_95:.3f}ms | wire={h_sz}B")
        print(f"Real-app /health    NO   access_log / [TIMING] print : p50={h_sil_50:.3f}ms | p95={h_sil_95:.3f}ms | wire={h_sz}B")
        print(f"Logging stdout cost on /health:                        +{h_live_50 - h_sil_50:.3f}ms p50")
        print("-" * 90)
        print(f"Real-app /workspace WITH access_log + [TIMING] print : p50={w_live_50:.3f}ms | p95={w_live_95:.3f}ms | wire={w_sz}B (gzipped)")
        print(f"Real-app /workspace NO   access_log / [TIMING] print : p50={w_sil_50:.3f}ms | p95={w_sil_95:.3f}ms | wire={w_sz}B (gzipped)")
        print(f"Logging stdout cost on /workspace:                     +{w_live_50 - w_sil_50:.3f}ms p50")
        print(f"Workspace Auth + Projection + Pydantic + GZip vs Silent Health: +{w_sil_50 - h_sil_50:.3f}ms p50")
        print("=" * 90)
    finally:
        p.terminate()
        p.wait(timeout=3)
        if os.path.exists(tmp):
            os.remove(tmp)


if __name__ == "__main__":
    main()
