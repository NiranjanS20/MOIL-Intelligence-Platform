"""
Security Mini-Pass Verification Tests:
1. /model-predict requires deps.require_role (401 unauth, 403 industry_viewer, 200 admin/site_manager).
2. /auth/login returns Cache-Control: no-store.
3. Default JWT_SECRET fails closed unless ENV=local.
4. /reports/{report_id} and /reports/download/{report_id} enforce auth, ownership/role checks,
   strict UUID validation, and perform file checks off the event loop via asyncio.to_thread.
"""
import asyncio
import os
import tempfile
import uuid
from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from app.core.config import DEFAULT_DEV_JWT_SECRET, Settings
from app.core.security import generate_demo_token
from app.db.session import get_db_session
from app.main import app


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_model_predict_requires_auth_and_blocks_industry_viewer(client):
    payload = {"latitude": 21.55, "longitude": 79.70}
    for path in ("/api/v1/mines/model-predict", "/api/v1/prospectivity/model-predict"):
        assert client.post(path, json=payload).status_code == 401

        iv_tok = generate_demo_token("industry_viewer", "Tata Steel")
        assert client.post(path, json=payload, headers={"Authorization": f"Bearer {iv_tok}"}).status_code == 403

        sm_tok = generate_demo_token("site_manager", "Priya Sharma", assigned_mine_id="dongri-buzurg")
        assert client.post(path, json=payload, headers={"Authorization": f"Bearer {sm_tok}"}).status_code == 200

        adm_tok = generate_demo_token("admin", "Admin User")
        assert client.post(path, json=payload, headers={"Authorization": f"Bearer {adm_tok}"}).status_code == 200


def test_login_sets_cache_control_no_store(client):
    resp = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert resp.status_code == 200
    assert resp.headers.get("cache-control") == "no-store"


def test_default_jwt_secret_fails_closed_outside_local(monkeypatch):
    # Clear conftest.py's ENV=local override to test the class defaults directly
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.delenv("JWT_SECRET", raising=False)
    # Default Settings (no ENV arg, no .env override) must default to production & fail closed
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(_env_file=None)

    # Subprocess verification: clean process with ENV unset + default JWT_SECRET fails startup, ENV=local succeeds
    import subprocess, sys
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    base_env = {k: v for k, v in os.environ.items() if k not in ("ENV", "JWT_SECRET")}
    fail_proc = subprocess.run(
        [sys.executable, "-c", "from app.core.config import Settings; Settings(_env_file=None)"],
        cwd=backend_dir,
        env=base_env,
        capture_output=True,
        text=True,
    )
    assert fail_proc.returncode != 0
    assert "JWT_SECRET" in (fail_proc.stderr + fail_proc.stdout)

    ok_env = dict(base_env, ENV="local")
    ok_proc = subprocess.run(
        [sys.executable, "-c", "from app.core.config import Settings; s = Settings(_env_file=None); assert s.ENV == 'local'"],
        cwd=backend_dir,
        env=ok_env,
        capture_output=True,
        text=True,
    )
    assert ok_proc.returncode == 0, ok_proc.stderr

    # ENV=local permits dev secret
    local_cfg = Settings(ENV="local", JWT_SECRET=DEFAULT_DEV_JWT_SECRET)
    assert local_cfg.JWT_SECRET == DEFAULT_DEV_JWT_SECRET

    # Non-local environment with default or empty JWT_SECRET must fail closed
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(ENV="production", JWT_SECRET=DEFAULT_DEV_JWT_SECRET)

    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(ENV="staging", JWT_SECRET="")

    # Non-local with explicit strong secret succeeds
    prod_cfg = Settings(ENV="production", JWT_SECRET="prod-32byte-rotated-secret-value-01")
    assert prod_cfg.ENV == "production"


def test_reports_status_and_download_auth_uuid_ownership_and_off_loop(client):
    valid_id = str(uuid.uuid4())
    admin_tok = generate_demo_token("admin", "Admin User")
    sm_dongri = generate_demo_token("site_manager", "Priya Sharma", assigned_mine_id="dongri-buzurg")
    iv_tok = generate_demo_token("industry_viewer", "Tata Steel")

    # 1. Unauthenticated requests rejected before DB
    assert client.get(f"/api/v1/reports/{valid_id}").status_code == 401
    assert client.get(f"/api/v1/reports/download/{valid_id}").status_code == 401

    # 2. Invalid UUID rejected with 400 (even with auth)
    assert client.get("/api/v1/reports/not-a-uuid", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 400
    assert client.get("/api/v1/reports/download/not-a-uuid", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 400

    # 3. Ownership & role enforcement + off-event-loop file check using temporary PDF inside OUTPUT_DIR
    from app.reporting import pdf_service
    os.makedirs(pdf_service.OUTPUT_DIR, exist_ok=True)
    tmp_pdf = os.path.join(pdf_service.OUTPUT_DIR, f"{valid_id}.pdf")
    with open(tmp_pdf, "wb") as f:
        f.write(b"%PDF-1.4\n%test\n")

    current_row = {
        "row": ("generated", tmp_pdf, "sha256-abc", "admin_mine", "tirodi", "other_user"),
        "dl_row": ("generated", tmp_pdf, "admin_mine", "tirodi", "other_user"),
    }

    class FakeResult:
        def __init__(self, r):
            self._r = r
        def fetchone(self):
            return self._r

    class FakeDB:
        async def execute(self, stmt, params=None):
            sql = str(stmt)
            if "content_hash" in sql:
                return FakeResult(current_row["row"])
            return FakeResult(current_row["dl_row"])

    async def override_db():
        yield FakeDB()

    app.dependency_overrides[get_db_session] = override_db
    try:
        # Tirodi admin_mine report: forbidden for Dongri site_manager and for industry_viewer
        assert client.get(f"/api/v1/reports/{valid_id}", headers={"Authorization": f"Bearer {sm_dongri}"}).status_code == 403
        assert client.get(f"/api/v1/reports/download/{valid_id}", headers={"Authorization": f"Bearer {sm_dongri}"}).status_code == 403
        assert client.get(f"/api/v1/reports/{valid_id}", headers={"Authorization": f"Bearer {iv_tok}"}).status_code == 403
        assert client.get(f"/api/v1/reports/download/{valid_id}", headers={"Authorization": f"Bearer {iv_tok}"}).status_code == 403

        # Admin can check status & download; verify file existence check goes through asyncio.to_thread
        r_stat = client.get(f"/api/v1/reports/{valid_id}", headers={"Authorization": f"Bearer {admin_tok}"})
        assert r_stat.status_code == 200
        assert r_stat.json()["report_id"] == valid_id

        with patch("app.reporting.routes.asyncio.to_thread", wraps=asyncio.to_thread) as to_thread_spy:
            r_dl = client.get(f"/api/v1/reports/download/{valid_id}", headers={"Authorization": f"Bearer {admin_tok}"})
            assert r_dl.status_code == 200
            assert to_thread_spy.called

        # Industry report: industry_viewer allowed, site_manager denied
        current_row["row"] = ("generated", tmp_pdf, "sha256-ind", "industry", None, "tata_steel")
        current_row["dl_row"] = ("generated", tmp_pdf, "industry", None, "tata_steel")
        assert client.get(f"/api/v1/reports/{valid_id}", headers={"Authorization": f"Bearer {iv_tok}"}).status_code == 200
        assert client.get(f"/api/v1/reports/download/{valid_id}", headers={"Authorization": f"Bearer {iv_tok}"}).status_code == 200
        assert client.get(f"/api/v1/reports/{valid_id}", headers={"Authorization": f"Bearer {sm_dongri}"}).status_code == 403
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        if os.path.exists(tmp_pdf):
            os.remove(tmp_pdf)
