# MOIL Dongri Buzurg Platform — Final Caching & Latency Report (Phase 4)
**SIH 2026 PS 26009 | Measured, Role-Safe, Demo-Resilient Caching**  
**Active Git Branch:** `perf/caching` (working tree at `d8efd29`, unmerged)  
**Topology:** Single-origin FastAPI app (`127.0.0.1:8000`) serving `/api/v1/*`, `/static/*`, and `frontend/dist` SPA fallback

---

## 1. Measurement Methodology & Clients

Every latency, transfer-size, and blocking figure in this Phase 4 report is **browser-measured** under explicit tool configurations (no mixed `httpx.AsyncClient` Phase 0 numbers and no cross-client extrapolations):
1. **Lighthouse Mobile (4× CPU Slowdown Multiplier, `--only-categories=performance`, cache cleared):**
   - **Shipped Single-Origin Build (With Hero Video, `http://127.0.0.1:8000/`):** **Median of 3 runs** (`reports/lh_ab_with_video_{1,2,3}.json`).
   - **A/B Experiment (Hero Video Removed, `http://127.0.0.1:8000/`):** **Median of 3 runs** (`reports/lh_ab_no_video_{1,2,3}.json`), after which `Hero.tsx` was restored unchanged.
   - **Historical Milestone Captures (Single Run Each, `http://127.0.0.1:4173/`):** Pre-split single-bundle baseline (`reports/lighthouse_before.json`) and Gate 2 code-split milestone (`reports/lighthouse_after.json`).
2. **Playwright Headless Chromium + Chrome DevTools Protocol:**
   - Pre-split landing & workspace baseline (`reports/caching_phase_1_report.md`) vs post-optimization (`scripts/measure_browser_before.py`, `scripts/verify_phase2_browser.py`, `scripts/smoke_crawl_and_single_origin.py`).

---

## 2. Browser Before vs After Comparison

### 2.1 Landing Page Load Performance (Lighthouse Mobile, 4× CPU Throttle)

| Metric (Measurement Client: Lighthouse Mobile 4× CPU) | Historical Pre-Split Baseline *(1 run, `lighthouse_before.json`)* | Historical Gate 2 Code-Split *(1 run, `lighthouse_after.json`)* | Final Single-Origin Shipped (With Video) **(Median of 3 runs)** | A/B Experiment: Hero Video Removed **(Median of 3 runs)** |
|---|---|---|---|---|
| **Performance Score** | `27 / 100` | `68 / 100` | **`68 / 100`** *(68, 83, 68)* | **`79 / 100`** *(79, 90, 77)* |
| **First Contentful Paint (FCP)** | `14.3 s` | `1.5 s` | **`1.97 s`** *(1505, 1968, 2534 ms)* | **`1.47 s`** *(1464, 1500, 1471 ms)* |
| **Largest Contentful Paint (LCP)** | `14.3 s` | `1.5 s` | **`1.97 s`** *(1505, 1968, 2534 ms)* | **`1.47 s`** *(1464, 1500, 1471 ms)* |
| **Total Blocking Time (TBT)** | `2,140 ms` | `2,030 ms` | **`975 ms`** *(2086, 420, 975 ms)* | **`894 ms`** *(894, 376, 1037 ms)* |
| **Speed Index (SI)** | `19.2 s` | `5.3 s` | **`5.26 s`** *(5138, 5280, 5261 ms)* | **`2.58 s`** *(2578, 2546, 3126 ms)* |
| **Time to Interactive (TTI)** | `37.3 s` | `5.8 s` | **`4.12 s`** *(4123, 3294, 4529 ms)* | **`3.32 s`** *(3308, 3318, 3946 ms)* |
| **Total Byte Weight** | `11,165 KiB` (`11,432,675 B`) | `8,745 KiB` (`8,955,005 B`) | **`1,240 KiB`** (`1,269,517 B`) | **`398 KiB`** (`407,300 B`) |

*(Removing the `<video>` element shows a `+11 pt` median Lighthouse uplift and `-67.9%` wire bytes; per design requirements, the hero video design is kept intact.)*

### 2.2 First-Load & Interactive Asset Transfers (Playwright Chromium CDP, Cache Disabled)

| Scenario (Measurement Client: Playwright Chromium CDP) | Pre-Split Baseline (`caching_phase_1_report.md`) | Gate 3 Optimized Bundle (`measure_browser_before.py` / `verify_phase2_browser.py`) | Delta |
|---|---|---|---|
| **Landing Full Scroll Transfer Bytes** | `11,432,808 B` (`10.90 MB`, `23` reqs) | **`1,438,962 B`** (`1.37 MB`, `15` reqs) | **-87.4%** |
| **Landing JS Transferred (Wire)** | `2,588,472 B` (`8.88 MB` raw) | **`120,802 B`** (`119,765 B` `index` + `1,037 B` runtime) | **-95.3%** |
| **Material Symbols Font (Wire)** | `1,147,162 B` external full variable font | **`24,844 B`** local subset `.woff2` (`172` icons) | **-97.8%** |
| **Hero Video (`ff31-*.mp4` -> `hero-bg-optimized.mp4`)** | `3,301,353 B` | **`862,021 B`** | **-73.9%** |
| **Hero Poster PNG -> WebP (`dongri-buzurg-mine`)** | `1,016,893 B` | **`98,750 B`** | **-90.3%** |
| **Three.js / ECharts / MapLibre on Landing** | Eagerly bundled in initial JS | **`0 B`** (lazy-loaded by route/view) | **Eliminated** |
| **Plotly (`CrossSectionDrawer`) Before Clicking Drawer** | Eagerly bundled in initial JS | **`0 B`** (`1,405,297 B` wire only when opened) | **Deferred 100%** |

### 2.3 Workspace Mine Switch, Revisit & Single-Origin Serving (Playwright Chromium)

| Workflow (Measurement Client: Playwright Chromium) | Before / Cross-Origin | After / Single-Origin | Observed Outcome |
|---|---|---|---|
| **Mine Switch (`Dongri Buzurg -> Tirodi`) vs Revisit (`Tirodi -> Dongri Buzurg`)** *(Playwright `performance.now()` click -> state -> 2× rAF)* | Cold switch: **`243.30 ms`** (`5` `/api/v1/mines/*` calls) | Warm L1 revisit: **`60.60 ms`** (**`0`** network calls) | **-75.1%** UI switch time; `0` redundant network round-trips |
| **Cold Mine Select: Cross-Origin (`4173 -> 8000`) vs Single-Origin (`127.0.0.1:8000`)** *(Playwright CDP wall time until 5 workspace GETs + weather settle)* | Cross-origin (`measure_cors_and_logging.py` pre-Gate 3): **`3,270.4 ms`** (`6 OPTIONS` + `6 GET`); Cross-origin post-asset/logging (`measure_gate3_deltas.py`): **`1,463.5 ms`** (`6 OPTIONS` + `6 GET`) | Single-origin FastAPI SPA (`127.0.0.1:8000`, `smoke_crawl_and_single_origin.py`): **`2,381.0 ms`** (`0 OPTIONS` + `6 GET`) *(prior runs: `1,737.2 ms`, `1,970.3 ms`)* | Eliminated all `6 OPTIONS` preflights by serving SPA + `/api/v1` from one origin; earlier cross-origin wall-time drop came from asset/logging fixes, not `max_age` |
| **What-If Rapid Slider Burst (5 updates in 75ms)** *(Playwright network trace)* | Unbounded concurrent calls | **`1` POST `/simulate`** (250ms debounce + `AbortController` + monotonic `requestIdRef`) | Eliminated stale race overrides & redundant inference |
| **Weather External Browser Calls (`openweathermap.org`)** | Direct browser calls with `VITE_OPENWEATHER_API_KEY` | **`0`** direct calls (`/api/v1/weather/*` proxy + amber `Fallback Baseline (Offline)` badge) | Key removed from browser bundle; UI labels degraded state cleanly |

---

## 3. Single-Origin Architecture, Role Safety & Caching Guarantees

1. **Single-Origin Topology & Cache Headers (`backend/app/main.py`, `backend/app/core/config.py`):**
   - Registered `/api/v1/*` and `/static/*` (`NoCacheStaticFiles`) before mounting `SPADistStaticFiles(directory=settings.FRONTEND_DIST_DIR, html=True)` at `/` with default bind `127.0.0.1:8000` (`start.ps1` / `scripts/start_server.py`).
   - Built frontend with `VITE_API_BASE_URL=/api/v1`.
   - Verified HTTP response headers (`tests/test_single_origin_headers.py` + live check):
     - `/` & SPA routes (`/workspace/dongri-buzurg`): `Cache-Control: no-cache`
     - Content-hashed `/assets/index-*.js`: `Cache-Control: public, max-age=31536000, immutable`
     - Unhashed `/assets/*.webp` & `/static/*` rasters: `Cache-Control: no-cache` + `ETag`
     - Missing `/api/*` paths: `404` JSON (never HTML fallback)
2. **Backend In-Memory Caches & Async Isolation:**
   - **Workspace precomputation (`backend/app/services/workspace_service.py`):** Pre-computed per-mine ML payloads stored in memory and role-projected per request (`riskContributors` stripped for non-admins; `test_role_isolation.py`).
   - **Gemini adapter (`backend/app/services/gemini_service.py`):** `generate_text()` runs off the event loop (`generate_content_async` + timeout) backed by SHA-256 `TTLCache(256, 3600)` and `asyncio.shield()` in-flight coalescing. Responses include `fallback_reason` (`"no_key"` | `"timeout"` | `"error"` | `None`), explicit non-Gemini source labels, and never cache fallbacks.
   - **Gemini Auth & SDK Notes:** `/api/v1/{mines,prospectivity}/gemini-interpret` now requires any authenticated role (`deps.require_role(["admin", "site_manager", "industry_viewer"])`) and `CrossSectionDrawer.tsx` sends `getAuthHeader()`. Note: local `GEMINI_API_KEY` remains unset, and legacy `google-generativeai 0.8.6` `GenerationConfig` does not expose `thinking_config` (`thinking_level`); migrating behind `generate_text()` to `google-genai` is proposed when a live key is provisioned.
   - **What-If LRU (`backend/app/api/v1/whatif.py`) & Weather LKG (`backend/app/services/weather_service.py`):** Bounded `LRUCache(512)` with `round_to_step()` input normalization; server-side `httpx.AsyncClient(timeout=3.0)` weather proxy with `_lkg_store` + offline baseline.
   - **Reports Outage Handling (`backend/app/reporting/routes.py`):** Returns HTTP `503 Service Unavailable` when PostgreSQL is offline.
3. **Client L1 Cache (`frontend/src/services/apiClient.ts`):**
   - Stores per-role/per-user keyed GET responses (`120s` TTL) with in-flight deduplication, skips `/cause-analysis` for non-admins, and clears on login, logout, role change, `401`, and mutations (unless `{ preserveCache: true }`).
4. **Redis (Phase 3):** Cancelled per instructions — single-process Uvicorn serves all in-memory stores directly without external Redis infrastructure.

---

## 4. Verification Summary (Smoke Crawl, Tests & Repo Hygiene)

- **Multi-Role Playwright Smoke Crawl (`scripts/smoke_crawl_and_single_origin.py`):**
  - Crawled `33` views/tabs across `public`, `admin`, `site_manager`, and `industry_viewer` on `http://127.0.0.1:8000`:
  - **`0`** same-origin `4xx`/`5xx` HTTP responses, **`0`** console errors, **`0`** page errors, **`0`** `.material-symbols-outlined` ligatures falling back to plain text (`172`-icon subset loaded).
- **Leftover Asset Reference Scan:** `0` references to replaced `.png`/`.jpg`/`.mp4` filenames across `frontend/src`, `frontend/index.html`, and `backend/app`.
- **Backend Pytest Suite:** Verified `44 passed` (`backend/tests/`), including `test_route_guards.py`, `test_single_origin_headers.py`, `test_role_isolation.py`, `test_gemini_async.py`, and `test_phase2_features.py`.
- **Git Checks:** `git check-ignore -v env backend/.env` confirmed both are ignored (`.gitignore:63:env`, `.gitignore:42:.env`); conflict-marker scan across repo files found `0` hits; `perf/caching` remains unmerged with uncommitted working-tree changes (`42 files changed` relative to `d8efd29`).

---

## 5. Public-Route Security Backlog (Out of Scope)

1. `GET /api/v1/reports/{report_id}` and `GET /api/v1/reports/download/{report_id}` — add JWT/role ownership check and move sync `os.path.join` / `os.path.exists` off the async event loop.
2. `POST /api/v1/mines/model-predict` & `POST /api/v1/prospectivity/model-predict` — add `deps.require_role`.
3. `backend/app/core/config.py` `JWT_SECRET` default fallback — fail closed outside local dev.
4. `POST /api/v1/auth/login` — attach `Cache-Control: no-store`.
