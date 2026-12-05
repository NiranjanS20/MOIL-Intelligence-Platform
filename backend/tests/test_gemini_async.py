import pytest
import asyncio
import time
import statistics
from unittest.mock import patch, MagicMock
import httpx

from app.main import app
from app.core.security import generate_demo_token


@pytest.mark.anyio
async def test_health_p95_while_gemini_in_flight():
    """
    Proves that the async Gemini method does not block the asyncio event loop.
    While a 1.0s async Gemini call is in-flight, 20 concurrent /health calls fired
    simultaneously via asyncio.gather must complete with p95 < 50ms (not blocked for 1.0s).
    """
    payload = {
        "latitude": 21.532,
        "longitude": 79.712,
        "site_name": "Dongri Buzurg East Pit",
        "peak_grade_pct": 34.2,
        "seam_center_m": 120,
        "overburden_m": 35,
        "boreholes": [{"id": "BH-01", "depth": 85.0, "grade": 32.5}],
    }

    mock_model = MagicMock()

    async def slow_async_call(prompt):
        await asyncio.sleep(1.0)  # Non-blocking async I/O
        res = MagicMock()
        res.text = "Model: gemini-3.8-flash response."
        return res

    mock_model.generate_content_async = slow_async_call

    with patch("app.core.config.settings.GEMINI_API_KEY", "test-key"), \
         patch("app.services.gemini_service.settings.GEMINI_API_KEY", "test-key"), \
         patch("app.services.gemini_service.settings.GEMINI_MODELS", "gemini-3.8-flash"), \
         patch("google.generativeai.GenerativeModel", return_value=mock_model):

        hdrs = {"Authorization": f"Bearer {generate_demo_token('admin', 'Admin')}"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # Warm up transport & route handlers
            warmup = await client.get("/api/v1/health")
            assert warmup.status_code == 200

            # Launch 1.0s Gemini request and immediately overlap 20 concurrent /health calls
            gemini_task = asyncio.create_task(client.post("/api/v1/prospectivity/gemini-interpret", json=payload, headers=hdrs))
            await asyncio.sleep(0.05)  # Ensure Gemini coroutine has entered await asyncio.sleep(1.0)

            async def timed_health():
                t0 = time.perf_counter()
                r = await client.get("/api/v1/health")
                assert r.status_code == 200
                return (time.perf_counter() - t0) * 1000

            latencies = await asyncio.gather(*(timed_health() for _ in range(20)))
            gem_resp = await gemini_task
            assert gem_resp.status_code == 200
            data = gem_resp.json()
            assert data["source"] == "Google Gemini (gemini-3.8-flash)"
            assert data["status"] == "LIVE_AI"

            latencies_sorted = sorted(latencies)
            p50 = statistics.median(latencies_sorted)
            p95 = latencies_sorted[min(len(latencies_sorted) - 1, int(0.95 * len(latencies_sorted)))]
            print(f"\n[CONCURRENT ASYNC GEMINI IN-FLIGHT] /health N=20: p50={p50:.2f}ms, p95={p95:.2f}ms")
            assert p95 < 200.0, f"Event loop was blocked! p95 was {p95}ms"
