import asyncio
import pytest
from unittest.mock import patch, MagicMock
import httpx
from fastapi.testclient import TestClient

from app.main import app
from app.core.security import generate_demo_token
from app.services.gemini_service import clear_gemini_cache, generate_text
from app.services.weather_service import clear_weather_cache, seed_lkg_weather


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.mark.anyio
async def test_gemini_adapter_caching_and_coalescing():
    """
    Verifies generate_text() adapter:
    - First call hits SDK (cache_hit=False)
    - Second identical call returns cached entry (cache_hit=True) without hitting SDK again
    - Concurrent identical calls coalesce into 1 upstream SDK call
    """
    clear_gemini_cache()
    call_count = 0

    mock_model = MagicMock()

    async def slow_generate(prompt):
        nonlocal call_count
        call_count += 1
        await asyncio.sleep(0.1)
        res = MagicMock()
        res.text = "Synthesized Sausar manganese assessment."
        return res

    mock_model.generate_content_async = slow_generate

    with patch("app.services.gemini_service.settings.GEMINI_API_KEY", "test-key"), \
         patch("app.services.gemini_service.settings.GEMINI_MODELS", "gemini-3.8-flash"), \
         patch("google.generativeai.GenerativeModel", return_value=mock_model):
        # Concurrent coalescing check
        r1, r2 = await asyncio.gather(
            generate_text("Analyze Dongri Buzurg pit"),
            generate_text("Analyze Dongri Buzurg pit"),
        )
        assert call_count == 1
        assert r1["status"] == "LIVE_AI"
        assert r2["status"] == "LIVE_AI"
        assert r1["source"] == "Google Gemini (gemini-3.8-flash)"

        # Subsequent cached hit check
        r3 = await generate_text("Analyze Dongri Buzurg pit")
        assert call_count == 1
        assert r3["cache_hit"] is True
        assert r3["text"] == "Synthesized Sausar manganese assessment."


@pytest.mark.anyio
async def test_gemini_fallback_not_cached_and_explicit_source():
    """Fallback responses must require auth, carry explicit source + fallback_reason, and NOT be cached."""
    clear_gemini_cache()
    payload = {
        "latitude": 21.55, "longitude": 79.70, "site_name": "Dongri Buzurg",
        "peak_grade_pct": 42.0, "seam_center_m": 160, "overburden_m": 40,
        "boreholes": [{"id": "DH-01", "depth": 300, "dip": 85}],
    }

    with patch("app.services.gemini_service.settings.GEMINI_API_KEY", ""):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as ac:
            # Unauthenticated request must be rejected cleanly
            unauth = await ac.post("/api/v1/prospectivity/gemini-interpret", json=payload)
            assert unauth.status_code in (401, 403)

            # Admin and site_manager must succeed; industry_viewer must get 403
            for role, name in (("admin", "Admin"), ("site_manager", "Site Manager")):
                tok = generate_demo_token(role, name)
                resp = await ac.post(
                    "/api/v1/prospectivity/gemini-interpret",
                    json=payload,
                    headers={"Authorization": f"Bearer {tok}"},
                )
                assert resp.status_code == 200
                body = resp.json()
                assert body["status"] == "CALIBRATED_FALLBACK"
                assert body["fallback_reason"] == "no_key"
                assert body["cache_hit"] is False
                assert "Gemini" not in body["source"]

            iv_tok = generate_demo_token("industry_viewer", "Viewer")
            iv_resp = await ac.post(
                "/api/v1/prospectivity/gemini-interpret",
                json=payload,
                headers={"Authorization": f"Bearer {iv_tok}"},
            )
            assert iv_resp.status_code == 403


@pytest.mark.anyio
async def test_gemini_fallback_reasons_timeout_and_error():
    """Verify fallback_reason='timeout' and fallback_reason='error' deterministically."""
    clear_gemini_cache()

    async def hang(*_a, **_kw):
        await asyncio.sleep(1.0)

    mock_timeout = MagicMock()
    mock_timeout.generate_content_async = hang
    with patch("app.services.gemini_service.settings.GEMINI_API_KEY", "test-key"), \
         patch("app.services.gemini_service.settings.GEMINI_MODELS", "gemini-3.8-flash"), \
         patch("google.generativeai.GenerativeModel", return_value=mock_timeout):
        res_t = await generate_text("timeout prompt", timeout_s=0.05)
        assert res_t["status"] == "FALLBACK_ACTIVATED"
        assert res_t["fallback_reason"] == "timeout"

    async def boom(*_a, **_kw):
        raise RuntimeError("upstream 503")

    mock_err = MagicMock()
    mock_err.generate_content_async = boom
    with patch("app.services.gemini_service.settings.GEMINI_API_KEY", "test-key"), \
         patch("app.services.gemini_service.settings.GEMINI_MODELS", "gemini-3.8-flash"), \
         patch("google.generativeai.GenerativeModel", return_value=mock_err):
        res_e = await generate_text("error prompt", timeout_s=1.0)
        assert res_e["status"] == "FALLBACK_ACTIVATED"
        assert res_e["fallback_reason"] == "error"


def test_weather_endpoint_offline_and_lkg_fallback(client):
    """Weather endpoint returns calibrated baseline offline and LKG cache when upstream fails."""
    clear_weather_cache()

    # 1. Offline baseline
    r_base = client.get("/api/v1/weather/dongri-buzurg")
    assert r_base.status_code == 200
    d_base = r_base.json()
    assert d_base["isLive"] is False
    assert d_base["stale"] is True
    assert "Baseline" in d_base["source"]

    # 2. Seed LKG and simulate expired freshness + failed upstream -> serves LKG cleanly
    seed_lkg_weather("dongri-buzurg", {
        "temp": 29.5, "feelsLike": 31.0, "humidity": 72, "rainfallMm": 1.2,
        "weatherCondition": "Rain", "weatherIcon": "10d", "windSpeedKmh": 12.0,
        "city": "Dongri Buzurg Station", "isLive": True, "stale": False,
        "as_of": "2026-12-03T10:00:00Z",
    })
    from app.services import weather_service
    weather_service._fresh_until["dongri-buzurg"] = 0.0  # force expiry

    with patch("app.services.weather_service.settings.WEATHER_ENABLED", True), \
         patch("app.services.weather_service.settings.OPENWEATHER_API_KEY", "fake-key"), \
         patch("app.services.weather_service.fetch_current_weather", return_value=None):
        r_lkg = client.get("/api/v1/weather/dongri-buzurg")
        assert r_lkg.status_code == 200
        d_lkg = r_lkg.json()
        assert d_lkg["temp"] == 29.5
        assert d_lkg["isLive"] is False
        assert d_lkg["stale"] is True
        assert d_lkg["source"] == "Last-Known-Good Cache"


def test_reports_return_clean_503_when_postgres_down(client):
    """When PostgreSQL is unreachable, report endpoints return HTTP 503 instead of 500."""
    import uuid
    admin_tok = generate_demo_token("admin", "Admin User")
    hdrs = {"Authorization": f"Bearer {admin_tok}"}
    valid_uuid = str(uuid.uuid4())

    r_status = client.get(f"/api/v1/reports/{valid_uuid}", headers=hdrs)
    assert r_status.status_code == 503
    assert "unavailable" in r_status.json()["detail"].lower()

    r_dl = client.get(f"/api/v1/reports/download/{valid_uuid}", headers=hdrs)
    assert r_dl.status_code == 503

    r_admin = client.post("/api/v1/reports/admin/dongri-buzurg?period_start=2026-09-01&period_end=2026-09-30", headers=hdrs)
    assert r_admin.status_code == 503

    r_ind = client.post("/api/v1/reports/industry?period_start=2026-09-01&period_end=2026-09-30", headers=hdrs)
    assert r_ind.status_code == 503

    r_arch = client.patch(f"/api/v1/reports/{valid_uuid}/archive", headers=hdrs)
    assert r_arch.status_code == 503
