# MOIL Dongri Buzurg Platform — Caching Phase 1 Report (Revised Gate 1 Errata)
**SIH 2026 PS 26009 | Measured, Role-Safe, Demo-Resilient Caching**  
**Active Git Branch:** `perf/caching`  
**Gate:** Gate 1 (Conditionally Accepted — Errata & Corrections Verified)

---

## 1. Deviations from Original Prompt (Corrected)

The original Phase 1 report erroneously stated *"Deviations: None."* Below are the actual deviations identified in Phase 1 and corrected in this revision:

1. **Phantom Route Claims in Section 10.1:** Phase 1 initially listed `/admin/run-retraining`, `/admin/update-thresholds`, `/admin/trigger-backup`, and `/auth/demo-login` from stale notes without running `app.routes` introspection. Programmatic `app.routes` inspection proved those 4 routes do not exist in the backend (`demo-login` is only referenced in unused `frontend/src/apiClient.ts`).
2. **Aliased Prospectivity Paths Misquoted:** Without programmatic `app.routes` verification, Phase 1 initially misquoted `/api/v1/mines/features` and `/api/v1/mines/{mine_id}/gemini-interpret`. The actual aliased routes are `/api/v1/mines/gemini-interpret` and `/api/v1/mines/model-predict` (alongside `/api/v1/prospectivity/*`).
3. **Python Dict L1 Simulation Instead of In-Browser Measurement:** Phase 1 initially reported `0.0008 ms` from `scripts/measure_mine_select_time.py` reading a Python dictionary. That figure is discarded and replaced with real Chromium Playwright `performance.now()` measurements (`208.80 ms` cold switch vs `37.40 ms` warm revisit with 0 network calls).
4. **In-Memory `ASGITransport` Floor Test Without Real Sockets / Interleaving:** Phase 1 initially used single-pass `httpx.ASGITransport` and reported a non-reproducible `"26% tail latency reduction"`. Replaced with real-socket Uvicorn TCP keep-alive benchmarks and 5 interleaved A/B rounds (`N=200` per round); the `"26%"` claim is dropped (`+12.7%` median p50, `+6.5%` median p95).
5. **Sequential `/health` Gemini Test & Missing Before Baseline:** `test_gemini_async.py` initially fired `/health` sequentially (`await asyncio.sleep(0.02)`), and lacked a "before" sync measurement. Replaced with concurrent `/health` overlapping over a real Uvicorn socket (`761.24 ms p50` before vs `21.19 ms p50` after) and concurrent `asyncio.gather` pytest coverage.
6. **Incomplete Mine-Scoped Route Isolation & UI Empty State:** Phase 1 initially fixed only `workspace.py` while leaving `forecasting.py`, `shortfall.py`, `corrective_action.py`, `prospectivity.py`, and `cause_analysis.py` importing `app.core.security.require_role` (without mine isolation), and left the UI showing fallback/hardcoded SHAP data instead of an explicit `"Restricted"` state. All 6 mine-scoped route modules now use `app.api.v1.deps.require_role`, and `MineWorkspace.tsx` renders `"Restricted — Admin Access Required"`.
7. **Secret Scan & Static Asset Relevance:** Phase 1 missed root `env` (`VITE_OPENWEATHER_API_KEY`, `VITE_NASA_EARTHDATA_TOKEN`) and commit `afa5e9a`, erroneously claiming *"Zero production API keys"*, and listed unserved `data/` `.gpkg`/`.pdf` files instead of actual Chrome DevTools network transfers. Both are corrected below.

---

## 2. Gemini Verification (a, b, c)

### (a) Sync (Before) vs Async (After) Concurrent `/health` Test (`scripts/bench_gemini_sync_vs_async.py`)
Measured over real Uvicorn TCP sockets (single worker event loop): 20 concurrent `/health` requests launched while a 1.0s `POST /api/v1/prospectivity/gemini-interpret` call is in-flight:

```
-------
GEMINI REAL-SOCKET CONCURRENCY TEST: BEFORE (Sync) vs AFTER (Async)
-------
[BEFORE (Sync generate_content in async def)] Gemini HTTP=200 (1023.4ms) | Concurrent /health N=20: p50=761.24ms | p95=951.17ms | min=572.12ms | max=951.17ms
[AFTER  (Async generate_content_async)    ] Gemini HTTP=200 (1047.5ms) | Concurrent /health N=20: p50=21.19ms  | p95=39.85ms  | min=17.45ms  | max=39.85ms
Delta: p50 761.24ms -> 21.19ms | p95 951.17ms -> 39.85ms
-------
```
*(In-process concurrent `asyncio.gather` pytest `backend/tests/test_gemini_async.py` also passes with 20 simultaneous queued `/health` calls completing at `p50=51.76ms, p95=63.67ms` vs >1000ms if blocked.)*

### (b) Live SDK Smoke Test & Configured Model Check
- **Configured `GEMINI_API_KEY`:** Empty (`False`, length `0`) in `backend/.env`, `settings.GEMINI_API_KEY`, and OS environment.
- **Installed SDK:** `google-generativeai 0.8.6` (deprecated by Google in favor of `google-genai`).
- **Configured Fallback Model Order:** `['gemini-1.5-flash', 'gemini-1.5-pro', 'gemini-2.0-flash', 'gemini-pro']`.
- **Instantiation Check:** `genai.GenerativeModel("gemini-1.5-flash")` instantiated `models/gemini-1.5-flash`. Live remote API execution was skipped because no API key is present locally. Because no live key is available to smoke-test `google-genai` against Google's servers before demo day, `google-generativeai` is kept behind `generate_text()` (`backend/app/services/gemini_service.py`) for post-demo SDK migration.

### (c) Fallback Response Source Labeling
Verified live route (`POST /api/v1/prospectivity/gemini-interpret`) and `frontend/src/components/CrossSectionDrawer.tsx`:
```
Fallback HTTP status: 200
Fallback source: MOIL Central Geological Engine (Deterministic Sausar Model)
Fallback status: CALIBRATED_FALLBACK
Fallback api_key_configured: False
```
Updated `CrossSectionDrawer.tsx` so fallback source defaults to `'MOIL Central Geological Engine (Deterministic Sausar Model)'` (removed `'Google Gemini Pro / MOIL Geological Engine'`) and card heading renders `'MOIL GEOLOGICAL ENGINE INTERPRETATION & DGMS/IBM COMPLIANCE BRIEF'` whenever `source` does not contain `'gemini'`.

---

## 3. Client L1 In-Browser Time-to-Data (`scripts/measure_browser_before.py`)

Discarded Python dict benchmark (`0.0008 ms`). Replaced with real Chromium Playwright (`performance.now()` from click → network/L1 cache → React state → 2× `requestAnimationFrame` paint) on `MineWorkspace`:

```
-------
IN-BROWSER CLIENT L1 MEASUREMENT (Chrome performance.now: click -> fetch/cache -> state -> rAF paint)
-------
Cold Mine Switch (Dongri Buzurg -> Tirodi):   208.80 ms | Network calls fired: 5 ['mines/tirodi/workspace', 'mines/tirodi/forecasting', 'mines/tirodi/shortfall', 'mines/tirodi/cause-analysis', 'mines/tirodi/corrective-action']
Warm Mine Revisit (Tirodi -> Dongri Buzurg):  37.40 ms  | Network calls fired: 0 []
-------
```
*(Initial cold load Dongri Buzurg `PerformanceResourceTiming` parallel API max duration: `186.10 ms` across 5 endpoints.)*

---

## 4. Real-Socket Floor Experiment & Reconciliation (`scripts/bench_floor_real_socket.py`, `scripts/reconcile_floor.py`)

### Methodology
- **Socket Type:** Real Uvicorn TCP sockets on `127.0.0.1` (HTTP/1.1 keep-alive via `httpx.Client`, `log_level="error"`, `access_log=False`).
- **Sample Size:** `N = 200` measured requests per layer after 25 warmup requests; 5 interleaved A/B rounds (`A->B`, `B->A`, `A->B`, `B->A`, `A->B`) at `N = 200` each (1,000 measured requests per variant).

### Cumulative Per-Layer Cost
```
1. Bare ASGI (TCP Socket)           | N=200 | p50=1.736ms | p95=2.597ms | mean=1.853ms | delta_p50=+1.736ms
2. Bare FastAPI Route               | N=200 | p50=2.211ms | p95=3.178ms | mean=2.343ms | delta_p50=+0.475ms
3. + CORSMiddleware                 | N=200 | p50=2.605ms | p95=4.054ms | mean=2.699ms | delta_p50=+0.394ms
4. + GZipMiddleware                 | N=200 | p50=2.350ms | p95=3.888ms | mean=2.441ms | delta_p50=-0.255ms
5. + Timing (BaseHTTPMiddleware)    | N=200 | p50=2.356ms | p95=3.838ms | mean=2.599ms | delta_p50=+0.006ms
6. + Auth Dep (with BaseHTTP)       | N=200 | p50=2.668ms | p95=4.603ms | mean=3.065ms | delta_p50=+0.312ms
7. + Auth Dep (with Pure ASGI)      | N=200 | p50=2.601ms | p95=5.105ms | mean=3.188ms | delta_p50=+0.245ms
```

### Interleaved 5-Round A/B Results (`BaseHTTP+Auth` vs `PureASGI+Auth`)
```
Round 1 (A->B) | BaseHTTP p50=3.622ms p95=5.687ms | PureASGI p50=4.017ms p95=5.444ms | Diff p50=-0.395ms p95=+0.243ms
Round 2 (B->A) | BaseHTTP p50=4.048ms p95=5.753ms | PureASGI p50=4.026ms p95=4.924ms | Diff p50=+0.021ms p95=+0.829ms
Round 3 (A->B) | BaseHTTP p50=2.586ms p95=4.454ms | PureASGI p50=2.742ms p95=4.610ms | Diff p50=-0.156ms p95=-0.155ms
Round 4 (B->A) | BaseHTTP p50=2.959ms p95=4.931ms | PureASGI p50=2.318ms p95=3.707ms | Diff p50=+0.641ms p95=+1.224ms
Round 5 (A->B) | BaseHTTP p50=3.140ms p95=4.923ms | PureASGI p50=2.391ms p95=3.805ms | Diff p50=+0.749ms p95=+1.118ms
-----------------------------------------------------------------------------------------------
BaseHTTP+Auth  | Median p50=3.140ms (range 2.586-4.048) | Median p95=4.931ms (range 4.454-5.753)
PureASGI+Auth  | Median p50=2.742ms (range 2.318-4.026) | Median p95=4.610ms (range 3.707-5.444)
Interleaved Median Savings: p50=+0.398ms (+12.7%) | p95=+0.322ms (+6.5%)
```
*(The `"26%"` figure is dropped; `PureASGITimingMiddleware` yields `+12.7%` median p50 and `+6.5%` median p95 while avoiding `BaseHTTPMiddleware` streaming/contextvars allocation.)*

### Reconciliation with Phase 0 (`6.1 ms` `/health`, `9.5 ms` `/workspace`)
Measured against the real app via `scripts/reconcile_floor.py` (`N=100`, `httpx.Client`, after `PureASGITimingMiddleware` conversion):
- Real-app `/health` (`WITH access_log + [TIMING] print`): `p50=2.294ms | p95=4.444ms | wire=55B`
- Real-app `/workspace` (`WITH access_log + [TIMING] print`): `p50=3.838ms | p95=6.221ms | wire=4486B (gzipped)` (`NO access_log/print`: `p50=3.143ms | p95=5.216ms`)
- Why Phase 0 measured higher (`6.1 ms` `/health`, `9.5 ms` `/workspace`):
  1. Phase 0 ran pre-Phase-1 `BaseHTTPMiddleware` on Windows `httpx.AsyncClient` (`asyncio` ProactorEventLoop socket scheduling overhead per request vs sync `httpx.Client` keep-alive in the floor test).
  2. Real `/workspace` additionally pays JWT verification + role/mine isolation + Pydantic projection + `4,486 B` JSON serialization + `GZipMiddleware` level-6 compression + `[TIMING] print()`/`access_log` stdout flush (`+0.695ms p50` on `/workspace`).

---

## 5. Role Isolation & UI Restricted State

### Pre-Change Guard Verification
Confirmed via `git show HEAD:backend/app/api/v1/workspace.py`:
- Before Phase 1, `workspace.py` imported `from app.core.security import require_role`, which only verified `user_role in ["admin", "site_manager"]` and performed **no `assigned_mine_id` check** — so cross-mine requests by a `site_manager` (e.g. `dongri-buzurg` manager requesting `/api/v1/mines/tirodi/workspace`) returned **`200 OK`**.
- The same defect existed on `forecasting.py`, `shortfall.py`, `corrective_action.py`, and `prospectivity.py`. All 6 mine-scoped route modules (`workspace.py`, `forecasting.py`, `shortfall.py`, `corrective_action.py`, `prospectivity.py`, `cause_analysis.py`) now import `require_role` from `app.api.v1.deps`.

### Warm-Cache Role Matrix Output (`backend/tests/test_role_isolation.py` — All Passed)
- `site_manager` (`dongri-buzurg`) on `tirodi` (all 7 GET routes + `POST /whatif/tirodi/simulate`): **`403 Forbidden`**
- `industry_viewer` on `dongri-buzurg` (all 7 GET routes + `POST /whatif/dongri-buzurg/simulate`): **`403 Forbidden`**
- `site_manager` on `dongri-buzurg` `/workspace`: `200 OK` with `riskContributors: []`; warm cache untouched (`admin` still receives 4 contributors).
- **UI Restricted State (`MineWorkspace.tsx`):** Non-admin callers (`site_manager`, `industry_viewer`) now render explicit `[data-testid="shap-restricted-state"]` and `[data-testid="shortfall-shap-restricted"]` cards reading **"Restricted — Admin Access Required"** instead of empty ECharts or fallback/hardcoded SHAP weights.

---

## 6. Programmatic Route Inventory (`scripts/programmatic_route_inventory.py`)

Generated directly from `app.routes` (unwrapping FastAPI `_IncludedRouter` instances):
- **Built-in routes (4):** `GET /openapi.json`, `GET /docs`, `GET /docs/oauth2-redirect`, `GET /redoc`
- **Mounts (1):** `MOUNT /static -> NoCacheStaticFiles`
- **APIRoutes (24 route registrations = 21 unique handlers + 3 duplicate mounts of `prospectivity_router`):**

| # | Method | Path | Mode | Auth Dependency | Blocking in Async | Handler |
|---|---|---|---|---|---|---|
| 01 | `POST` | `/api/v1/auth/login` | sync | PUBLIC | none | `app.api.v1.auth.login` |
| 02 | `GET` | `/api/v1/auth/me` | sync | PUBLIC | none | `app.api.v1.auth.get_current_user_info` |
| 03 | `GET` | `/api/v1/mines/{mine_id}/workspace` | sync | `deps.require_role(['admin', 'site_manager'])` | none | `app.api.v1.workspace.get_mine_workspace` |
| 04 | `GET` | `/api/v1/health` | sync | PUBLIC | none | `app.api.v1.health.health_check` |
| 05 | `GET` | `/api/v1/mines/{mine_id}/prospectivity` | sync | `deps.require_role(['admin', 'site_manager'])` | none | `app.api.v1.prospectivity.get_prospectivity` |
| 06 | `POST` | `/api/v1/mines/gemini-interpret` | async | PUBLIC | none | `app.api.v1.prospectivity.interpret_subsurface` |
| 07 | `POST` | `/api/v1/mines/model-predict` | sync | PUBLIC | none | `app.api.v1.prospectivity.predict_ore_grade` |
| 08 | `GET` | `/api/v1/prospectivity/{mine_id}/prospectivity` | sync | `deps.require_role(['admin', 'site_manager'])` | none | `app.api.v1.prospectivity.get_prospectivity` |
| 09 | `POST` | `/api/v1/prospectivity/gemini-interpret` | async | PUBLIC | none | `app.api.v1.prospectivity.interpret_subsurface` |
| 10 | `POST` | `/api/v1/prospectivity/model-predict` | sync | PUBLIC | none | `app.api.v1.prospectivity.predict_ore_grade` |
| 11 | `GET` | `/api/v1/mines/{mine_id}/forecasting` | sync | `deps.require_role(['admin', 'site_manager'])` | none | `app.api.v1.forecasting.get_forecasting` |
| 12 | `GET` | `/api/v1/mines/{mine_id}/shortfall` | sync | `deps.require_role(['admin', 'site_manager'])` | none | `app.api.v1.shortfall.get_shortfall` |
| 13 | `GET` | `/api/v1/mines/{mine_id}/cause-analysis` | sync | `deps.require_role(['admin'])` | none | `app.api.v1.cause_analysis.get_cause_analysis` |
| 14 | `GET` | `/api/v1/mines/{mine_id}/corrective-action` | sync | `deps.require_role(['admin', 'site_manager'])` | none | `app.api.v1.corrective_action.get_corrective_action` |
| 15 | `GET` | `/api/v1/whatif/{mine_id}/bounds` | async | PUBLIC | none | `app.api.v1.whatif.get_bounds` |
| 16 | `POST` | `/api/v1/whatif/{mine_id}/simulate` | async | `deps.require_role(['admin', 'site_manager'])` | none | `app.api.v1.whatif.run_simulation` |
| 17 | `GET` | `/api/v1/admin/overview` | sync | `security.require_role(['admin'])` | none | `app.api.v1.admin.get_admin_overview` |
| 18 | `GET` | `/api/v1/admin/model-governance` | sync | `security.require_role(['admin'])` | none | `app.api.v1.admin.get_model_governance` |
| 19 | `GET` | `/api/v1/admin/system-health` | sync | `security.require_role(['admin'])` | none | `app.api.v1.admin.get_system_health` |
| 20 | `POST` | `/api/v1/reports/admin/{mine_id}` | async | `deps.require_role(['admin', 'site_manager'])`, `get_db_session`, `verify_jwt` | none (bg PDF task) | `app.reporting.routes.generate_admin_report` |
| 21 | `POST` | `/api/v1/reports/industry` | async | `deps.require_role(['admin', 'industry_viewer'])`, `get_db_session`, `verify_jwt` | none (bg PDF task) | `app.reporting.routes.generate_industry_report` |
| 22 | `GET` | `/api/v1/reports/download/{report_id}` | async | PUBLIC | `os.path.join`, `os.path.exists` | `app.reporting.routes.download_report` |
| 23 | `GET` | `/api/v1/reports/{report_id}` | async | `get_db_session` | none | `app.reporting.routes.get_report_status` |
| 24 | `PATCH` | `/api/v1/reports/{report_id}/archive` | async | `deps.require_role(['admin'])`, `get_db_session` | none | `app.reporting.routes.archive_report` |

*Phantom route verification:* `run-retraining`, `update-thresholds`, `trigger-backup`, and `demo-login` are verified **absent** from `app.routes`.

---

## 7. Secret Scan Reconciliation & Git Tracking Status

- **`git ls-files env .env backend/.env .env.example backend/.env.example` output:**
  Only `.env.example` and `backend/.env.example` are tracked. **`env`, `.env`, and `backend/.env` are NOT git-tracked** (listed in `.gitignore`).
- **Uncommitted / Local Credential Presence (Reconciled with Phase 0):**
  - `env` (untracked, repo root): contains `VITE_OPENWEATHER_API_KEY` (32 chars) and `VITE_NASA_EARTHDATA_TOKEN` (676 chars).
  - `backend/.env` (untracked): contains `JWT_SECRET` (39 chars demo key).
  - `backend/app/core/config.py:11`: contains fallback `JWT_SECRET` default string.
  - Commit `afa5e9a` introduced `weatherService.ts` and `nasaEarthdataService.ts` which wired `VITE_OPENWEATHER_API_KEY` and `VITE_NASA_EARTHDATA_TOKEN` into frontend client bundles (`env` itself was excluded from tracking via `.gitignore`).
  - Phase 2 removes `VITE_OPENWEATHER_API_KEY` usage from the frontend bundle entirely (weather now runs via backend proxy). Human action remains required to rotate the exposed `VITE_OPENWEATHER_API_KEY` and `VITE_NASA_EARTHDATA_TOKEN` in local `env`.

---

## 8. Actual Browser-Downloaded Assets (Chrome CDP Transfer Sizes, Pre-Split)

Measured via Playwright CDP `Network.loadingFinished` (`encodedDataLength`) on `http://127.0.0.1:4173/`:

### First Load (`http://127.0.0.1:4173/`, 23 Requests, `11,432,808 B` / `10.90 MB` Transferred)
- `3,301,353 B` (206 Media): `/ff31-6f36-40d6-8de9-cbcd69e6527b.mp4`
- `2,588,472 B` (200 Script): `/assets/index-DdE2oc2F.js` (`8,884,239 B` raw)
- `1,147,162 B` (200 Font): Material Symbols Outlined `.woff2`
- `1,025,975 B` (200 Image): `/assets/dongri-buzurg-night.png`
- `1,016,893 B` (200 Image): `/assets/dongri-buzurg-mine.png`
- `511,784 B` .. `82,838 B` (200 Image): 10 mine preview `.jpg`s (`beldongri`, `tirodi`, `mansar`, `chikla`, `kandri`, `ukwa`, `gumgaon`, `balaghat`, `dongri-buzurg-night`, `sitapatore`)
- `55,221 B` (200 Stylesheet): `/assets/index-BIotiLel.css`
- `48,288 B` + `34,736 B` (200 Font): Inter & Hanken Grotesk `.woff2`

### Opening Prospectivity Tab (Dongri Buzurg, 33 Requests)
- `1,058,934 B` (200 Fetch): `/prospectivity/layers/dongri-buzurg/prospectivity.png?v=20260927_real_dem`
- `502,498 B` (200 Fetch): 32 ArcGIS World Imagery map tiles (`~17.6–20.3 KB` each)

*(None of the multi-megabyte `.gpkg` or `.pdf` files under `data/` are downloaded by the browser.)*

---

## 9. Admin Cache Invalidation

`frontend/src/services/apiClient.ts` now calls `clearClientCache()` automatically after `apiPost`, `apiPostRaw`, and `apiPatchRaw` mutations unless `{ preserveCache: true }` is specified (used exclusively by read-only `WhatIfSimulator` simulations). Explicit `clearClientCache()` calls are also wired into alert acknowledge/resolve actions in `AdminControlCenter.tsx`.
