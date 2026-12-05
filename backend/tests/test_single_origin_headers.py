"""
Single-Origin SPA & Cache-Control Header Verification:
- index.html and SPA fallback routes serve text/html with Cache-Control: no-cache
- Hashed /assets/* bundles serve with Cache-Control: public, max-age=31536000, immutable
- Unhashed assets and /static rasters serve with Cache-Control: no-cache + ETag
- Missing /api/* routes never fall back to index.html (return 404)
"""
import glob
import os
from fastapi.testclient import TestClient

from app.main import app
from app.core.config import settings


def test_single_origin_spa_and_cache_headers():
    if not os.path.isdir(settings.FRONTEND_DIST_DIR):
        return  # Skip if frontend/dist not built yet

    with TestClient(app) as client:
        # 1. Root index.html -> no-cache
        r_root = client.get("/")
        assert r_root.status_code == 200
        assert "text/html" in r_root.headers.get("content-type", "")
        assert r_root.headers.get("cache-control") == "no-cache"

        # 2. SPA fallback path -> index.html + no-cache
        r_spa = client.get("/workspace/dongri-buzurg")
        assert r_spa.status_code == 200
        assert "text/html" in r_spa.headers.get("content-type", "")
        assert r_spa.headers.get("cache-control") == "no-cache"

        # 3. Hashed /assets/*.js -> public, max-age=31536000, immutable
        hashed_js = glob.glob(os.path.join(settings.FRONTEND_DIST_DIR, "assets", "index-*.js"))
        assert hashed_js, "Expected built hashed index-*.js in frontend/dist/assets"
        asset_name = os.path.basename(hashed_js[0])
        r_asset = client.get(f"/assets/{asset_name}")
        assert r_asset.status_code == 200
        assert r_asset.headers.get("cache-control") == "public, max-age=31536000, immutable"

        # 4. Unhashed /assets/*.webp -> no-cache + ETag
        webp_path = os.path.join(settings.FRONTEND_DIST_DIR, "assets", "dongri-buzurg-mine.webp")
        if os.path.isfile(webp_path):
            r_img = client.get("/assets/dongri-buzurg-mine.webp")
            assert r_img.status_code == 200
            assert r_img.headers.get("cache-control") == "no-cache"
            assert "etag" in r_img.headers

        # 5. /static rasters -> no-cache + ETag
        if os.path.isdir(settings.DATA_DIR):
            static_files = [
                f for f in os.listdir(settings.DATA_DIR)
                if os.path.isfile(os.path.join(settings.DATA_DIR, f)) and f.endswith((".png", ".json", ".geojson"))
            ]
            if static_files:
                r_st = client.get(f"/static/{static_files[0]}")
                assert r_st.status_code == 200
                assert r_st.headers.get("cache-control") == "no-cache"
                assert "etag" in r_st.headers

        # 6. Missing /api route must NOT fall back to index.html
        r_missing_api = client.get("/api/v1/does-not-exist")
        assert r_missing_api.status_code == 404
        assert "text/html" not in r_missing_api.headers.get("content-type", "")
