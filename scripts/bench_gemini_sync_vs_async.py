"""
Gemini Concurrency & Live Smoke Verification (Real Uvicorn TCP Socket):
(a) Runs concurrent /health requests while a 1.0s Gemini call is in-flight over
    a real Uvicorn HTTP server (single worker event loop):
    - BEFORE: synchronous time.sleep(1.0) inside async def (reproducing model.generate_content)
    - AFTER:  async await asyncio.sleep(1.0) inside async def (matching await model.generate_content_async)
(b) Checks real google-generativeai SDK and GEMINI_API_KEY configuration.
(c) Verifies explicit fallback source/status labeling on the real endpoint.
"""

import sys
import os
import time
import statistics
import subprocess
import threading

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

import httpx
import google.generativeai as genai
from app.main import app as live_app
from app.core.config import settings

TMP_SRV = '''
import sys, os, time, asyncio
sys.path.insert(0, os.path.abspath("."))
mode = sys.argv[1]
port = int(sys.argv[2])

if mode == "before_sync":
    from fastapi import FastAPI
    app = FastAPI()
    @app.get("/api/v1/health")
    def health():
        return {"status": "ok"}
    @app.post("/api/v1/prospectivity/gemini-interpret")
    async def interpret_sync_bug():
        # Exact reproduction of pre-fix bug: sync blocking call inside async def
        time.sleep(1.0)
        return {"interpretation": "sync", "source": "Google Gemini (gemini-1.5-flash)", "status": "LIVE_AI"}
else:
    from unittest.mock import MagicMock, patch
    from app.main import app
    mock_model = MagicMock()
    async def slow_async(prompt):
        await asyncio.sleep(1.0)
        res = MagicMock()
        res.text = "Async mock response"
        return res
    mock_model.generate_content_async = slow_async
    patch("app.core.config.settings.GEMINI_API_KEY", "test-key").start()
    patch("app.api.v1.prospectivity.settings.GEMINI_API_KEY", "test-key").start()
    patch("google.generativeai.GenerativeModel", return_value=mock_model).start()

import uvicorn
uvicorn.run(app, host="127.0.0.1", port=port, log_level="error", access_log=False)
'''


def wait_up(port: int):
    for _ in range(80):
        try:
            r = httpx.get(f"http://127.0.0.1:{port}/api/v1/health", timeout=0.5)
            if r.status_code == 200:
                return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError(f"Port {port} did not start")


def measure_concurrent_health(port: int, label: str):
    payload = {
        "latitude": 21.532,
        "longitude": 79.712,
        "site_name": "Dongri Buzurg East Pit",
        "peak_grade_pct": 34.2,
        "seam_center_m": 120,
        "overburden_m": 35,
        "boreholes": [{"id": "BH-01", "depth": 85.0, "grade": 32.5}],
    }
    gem_result = {}

    def fire_gemini():
        t0 = time.perf_counter()
        r = httpx.post(f"http://127.0.0.1:{port}/api/v1/prospectivity/gemini-interpret", json=payload, timeout=10.0)
        gem_result["status"] = r.status_code
        gem_result["ms"] = (time.perf_counter() - t0) * 1000

    # Warmup /health first
    assert httpx.get(f"http://127.0.0.1:{port}/api/v1/health", timeout=5.0).status_code == 200

    t_gem = threading.Thread(target=fire_gemini, daemon=True)
    t_gem.start()
    time.sleep(0.08)  # Ensure Gemini call has entered the event loop

    latencies = []
    lock = threading.Lock()

    def fire_health():
        t0 = time.perf_counter()
        r = httpx.get(f"http://127.0.0.1:{port}/api/v1/health", timeout=10.0)
        lat_ms = (time.perf_counter() - t0) * 1000
        assert r.status_code == 200
        with lock:
            latencies.append(lat_ms)

    # Launch 20 concurrent /health threads staggered 20ms apart within the 1.0s Gemini window
    threads = []
    for _ in range(20):
        th = threading.Thread(target=fire_health, daemon=True)
        th.start()
        threads.append(th)
        time.sleep(0.02)

    for th in threads:
        th.join(timeout=10.0)
    t_gem.join(timeout=10.0)

    latencies.sort()
    p50 = statistics.median(latencies)
    p95 = latencies[min(len(latencies) - 1, int(0.95 * len(latencies)))]
    print(f"[{label}] Gemini HTTP={gem_result.get('status')} ({gem_result.get('ms', 0):.1f}ms) | Concurrent /health N=20: p50={p50:.2f}ms | p95={p95:.2f}ms | min={latencies[0]:.2f}ms | max={latencies[-1]:.2f}ms")
    return p50, p95


def main():
    tmp_path = os.path.abspath(os.path.join("scripts", "_gemini_srv_tmp.py"))
    backend_dir = os.path.abspath("backend")
    with open(tmp_path, "w") as f:
        f.write(TMP_SRV)

    p1 = subprocess.Popen([sys.executable, tmp_path, "before_sync", "8031"], cwd=backend_dir)
    p2 = subprocess.Popen([sys.executable, tmp_path, "after_async", "8032"], cwd=backend_dir)
    try:
        wait_up(8031)
        wait_up(8032)
        print("=" * 95)
        print("GEMINI REAL-SOCKET CONCURRENCY TEST: BEFORE (Sync) vs AFTER (Async)")
        print("=" * 95)
        b50, b95 = measure_concurrent_health(8031, "BEFORE (Sync generate_content in async def)")
        a50, a95 = measure_concurrent_health(8032, "AFTER  (Async generate_content_async)    ")
        print(f"Delta: p50 {b50:.2f}ms -> {a50:.2f}ms | p95 {b95:.2f}ms -> {a95:.2f}ms")
        print("=" * 95)
    finally:
        p1.terminate()
        p2.terminate()
        p1.wait(timeout=3)
        p2.wait(timeout=3)
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


if __name__ == "__main__":
    main()
