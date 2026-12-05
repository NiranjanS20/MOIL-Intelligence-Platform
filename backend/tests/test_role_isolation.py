import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.security import generate_demo_token
from app.services.workspace_service import get_workspace


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


MINE_GET_ROUTES = [
    "/api/v1/mines/{mine_id}/workspace",
    "/api/v1/mines/{mine_id}/forecasting",
    "/api/v1/mines/{mine_id}/shortfall",
    "/api/v1/mines/{mine_id}/corrective-action",
    "/api/v1/mines/{mine_id}/prospectivity",
    "/api/v1/prospectivity/{mine_id}/prospectivity",
    "/api/v1/mines/{mine_id}/cause-analysis",
]

WHATIF_PAYLOAD = {
    "equipment_uptime_pct": 85.0,
    "plant_availability_pct": 80.0,
    "blasting_delay_days": 1.0,
    "rainfall_mm": 40.0,
}


def _warm_cache(client: TestClient, admin_token: str):
    """Ensure workspace caches for both dongri-buzurg and tirodi are warm."""
    hdrs = {"Authorization": f"Bearer {admin_token}"}
    for mine in ("dongri-buzurg", "tirodi"):
        res = client.get(f"/api/v1/mines/{mine}/workspace", headers=hdrs)
        assert res.status_code == 200
        assert len(res.json()["data"]["riskContributors"]) > 0


def test_admin_receives_risk_contributors(client):
    """Admin receives full riskContributors in workspace response."""
    token = generate_demo_token("admin", "Admin User")
    res = client.get("/api/v1/mines/dongri-buzurg/workspace", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    data = res.json()["data"]
    assert "riskContributors" in data
    assert len(data["riskContributors"]) > 0


def test_site_manager_risk_contributors_stripped(client):
    """Site Manager must NEVER receive confidential SHAP riskContributors in workspace response."""
    admin_tok = generate_demo_token("admin", "Admin User")
    _warm_cache(client, admin_tok)

    token = generate_demo_token("site_manager", "Priya Sharma", assigned_mine_id="dongri-buzurg")
    res = client.get("/api/v1/mines/dongri-buzurg/workspace", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    data = res.json()["data"]
    assert "riskContributors" in data
    assert data["riskContributors"] == []  # Projected out!


def test_site_manager_cause_analysis_denied_403(client):
    """Site Manager is denied access to SHAP cause analysis endpoint (403 Forbidden)."""
    admin_tok = generate_demo_token("admin", "Admin User")
    _warm_cache(client, admin_tok)

    token = generate_demo_token("site_manager", "Priya Sharma", assigned_mine_id="dongri-buzurg")
    res = client.get("/api/v1/mines/dongri-buzurg/cause-analysis", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403
    assert "permission" in res.json()["detail"].lower() or "denied" in res.json()["detail"].lower()


@pytest.mark.parametrize("route_tpl", MINE_GET_ROUTES)
def test_site_manager_mine_mismatch_denied_403_all_get_routes(client, route_tpl):
    """Site Manager assigned to Dongri Buzurg receives 403 on every Tirodi mine-scoped GET route (warm cache)."""
    admin_tok = generate_demo_token("admin", "Admin User")
    _warm_cache(client, admin_tok)

    sm_token = generate_demo_token("site_manager", "Priya Sharma", assigned_mine_id="dongri-buzurg")
    url = route_tpl.format(mine_id="tirodi")
    res = client.get(url, headers={"Authorization": f"Bearer {sm_token}"})
    assert res.status_code == 403, f"Expected 403 on {url}, got {res.status_code}: {res.text}"


def test_site_manager_mine_mismatch_whatif_simulate_403(client):
    """Site Manager assigned to Dongri Buzurg receives 403 on Tirodi whatif simulation (warm cache)."""
    admin_tok = generate_demo_token("admin", "Admin User")
    _warm_cache(client, admin_tok)

    sm_token = generate_demo_token("site_manager", "Priya Sharma", assigned_mine_id="dongri-buzurg")
    res = client.post("/api/v1/whatif/tirodi/simulate", json=WHATIF_PAYLOAD, headers={"Authorization": f"Bearer {sm_token}"})
    assert res.status_code == 403


@pytest.mark.parametrize("route_tpl", MINE_GET_ROUTES)
def test_industry_viewer_denied_403_all_mine_get_routes(client, route_tpl):
    """Industry Viewer receives 403 Forbidden on every operational mine-scoped GET route (warm cache)."""
    admin_tok = generate_demo_token("admin", "Admin User")
    _warm_cache(client, admin_tok)

    ind_token = generate_demo_token("industry_viewer", "Tata Steel")
    url = route_tpl.format(mine_id="dongri-buzurg")
    res = client.get(url, headers={"Authorization": f"Bearer {ind_token}"})
    assert res.status_code == 403, f"Expected 403 on {url}, got {res.status_code}: {res.text}"


def test_industry_viewer_denied_whatif_simulate_403(client):
    """Industry Viewer receives 403 Forbidden on whatif simulation (warm cache)."""
    admin_tok = generate_demo_token("admin", "Admin User")
    _warm_cache(client, admin_tok)

    ind_token = generate_demo_token("industry_viewer", "Tata Steel")
    res = client.post("/api/v1/whatif/dongri-buzurg/simulate", json=WHATIF_PAYLOAD, headers={"Authorization": f"Bearer {ind_token}"})
    assert res.status_code == 403


def test_cache_immutability_after_site_manager_calls(client):
    """Calling /workspace as site_manager must not mutate the in-memory cache for subsequent admin calls."""
    sm_token = generate_demo_token("site_manager", "Priya Sharma", assigned_mine_id="dongri-buzurg")
    admin_token = generate_demo_token("admin", "Admin User")

    # 1. Warm call as site_manager
    res_sm = client.get("/api/v1/mines/dongri-buzurg/workspace", headers={"Authorization": f"Bearer {sm_token}"})
    assert res_sm.status_code == 200
    assert res_sm.json()["data"]["riskContributors"] == []

    # 2. In-memory cache source remains immutable
    raw_ws = get_workspace("dongri-buzurg")
    assert len(raw_ws.riskContributors) > 0

    # 3. Subsequent admin call still gets full riskContributors
    res_admin = client.get("/api/v1/mines/dongri-buzurg/workspace", headers={"Authorization": f"Bearer {admin_token}"})
    assert res_admin.status_code == 200
    assert len(res_admin.json()["data"]["riskContributors"]) > 0
