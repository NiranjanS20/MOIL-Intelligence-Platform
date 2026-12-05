import asyncio
import time
import statistics
import sys
import os
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath("backend"))

import httpx
from app.main import app

payload = {
    "latitude": 21.554,
    "longitude": 79.702,
    "site_name": "Dongri Buzurg",
    "peak_grade_pct": 46.2,
    "seam_center_m": 120,
    "overburden_m": 45,
    "boreholes": [{"id": "BH-01", "dist": 0.0, "depth": 140.0, "dip": 85.0}]
}

async def measure_health_p95(client: httpx.AsyncClient, count: int = 30) -> dict:
    latencies = []
    for _ in range(count):
        t0 = time.perf_counter()
        r = await client.get("/api/v1/health")
        lat = (time.perf_counter() - t0) * 1000
        if r.status_code == 200:
            latencies.append(lat)
        await asyncio.sleep(0.01) # 10ms between checks
    s = sorted(latencies)
    return {
        "p50": statistics.median(s),
        "p95": s[int(0.95 * len(s))],
        "p99": s[int(0.99 * len(s))],
        "mean": statistics.mean(s)
    }

async def run_scenario_blocking():
    print("=" * 70)
    print("SCENARIO 1: BEFORE FIX (Synchronous blocking model.generate_content)")
    print("=" * 70)
    
    mock_model = MagicMock()
    def slow_blocking_call(prompt):
        time.sleep(1.0) # BLOCKS THE THREAD / EVENT LOOP
        res = MagicMock()
        res.text = "Mocked geological interpretation (blocking)"
        return res
    mock_model.generate_content = slow_blocking_call
    
    with patch("app.core.config.settings.GEMINI_API_KEY", "mock-key"), \
         patch("app.api.v1.prospectivity.settings.GEMINI_API_KEY", "mock-key"), \
         patch("google.generativeai.GenerativeModel", return_value=mock_model):
        
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            baseline = await measure_health_p95(client, count=20)
            print(f"Health alone (no Gemini call):   p50={baseline['p50']:.2f}ms, p95={baseline['p95']:.2f}ms")
            
            gemini_task = asyncio.create_task(client.post("/api/v1/prospectivity/gemini-interpret", json=payload))
            await asyncio.sleep(0.02)
            
            concurrent_health = await measure_health_p95(client, count=20)
            gem_resp = await gemini_task
            print(f"Gemini call status: {gem_resp.status_code}, response: {gem_resp.json().get('source')}")
            print(f"Health while Gemini in flight:    p50={concurrent_health['p50']:.2f}ms, p95={concurrent_health['p95']:.2f}ms")
            print(f"--> EVENT LOOP WAS BLOCKED! p95 degraded to {concurrent_health['p95']:.1f}ms!")

if __name__ == "__main__":
    asyncio.run(run_scenario_blocking())
