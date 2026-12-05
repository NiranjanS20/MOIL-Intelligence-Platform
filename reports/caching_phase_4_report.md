# MOIL Dongri Buzurg Platform — Final Caching & Latency Report (Phase 4)
**SIH 2026 PS 26009 | Measured, Role-Safe, Demo-Resilient Caching**  
**Active Git Branch:** `perf/caching` (base tag `demo-candidate-1`, unmerged)  
**Topology:** Single-origin FastAPI app (`127.0.0.1:8000`) serving `/api/v1/*`, `/static/*`, and `frontend/dist` SPA fallback

---

## 1. Measurement Methodology & Clients

Every latency, transfer-size, and blocking figure in this Phase 4 report is **browser-measured** under its named harness (no mixed `httpx.AsyncClient` Phase 0 numbers, and cold-select timings are reported strictly within each respective script rather than compared across different scripts):
1. **Lighthouse Mobile (4× CPU Slowdown Multiplier, `--only-categories=performance`, cache cleared, `http://127.0.0.1:8000/`):**
   - **Shipped Single-Origin Build (With Hero Video):** **Median + min–max range across `N=3` runs** (`reports/lh_ab_with_video_{1,2,3}.json`).
   - **A/B Experiment (Hero Video Removed temporarily):** **Median + min–max range across `N=3` runs** (`reports/lh_ab_no_video_{1,2,3}.json`), after which `Hero.tsx` was restored unchanged.
   - *(Note: Earlier single-run exploratory captures `reports/lighthouse_before.json` (`27/100`, `11,165 KiB`) and `reports/lighthouse_after.json` (`68/100`, `8,745 KiB`) are kept strictly as single-run historical snapshots from before multi-run A/B collection.)*
2. **Playwright Headless Chromium + Chrome DevTools Protocol:**
   - Asset transfer audits (`scripts/measure_browser_before.py` & `scripts/verify_phase2_browser.py` with `Network.setCacheDisabled: true`).
   - Cold mine-select stage breakdown trace (`scripts/trace_cold_mine_select.py`, `N=5` runs on single-origin `http://127.0.0.1:8000`).
   - Multi-role smoke crawl & single-origin `OPTIONS` check (`scripts/smoke_crawl_and_single_origin.py`).

---

## 2. Browser Measurements

### 2.1 Landing Page Load Performance & Video A/B (Lighthouse Mobile, 4× CPU Throttle, `N=3` Each)

| Metric (Measurement Client: Lighthouse Mobile 4× CPU) | Shipped Single-Origin (With Hero Video, `N=3` Median [Range]) | A/B: Hero Video Removed (`N=3` Median [Range]) | A/B Delta |
|---|---|---|---|
| **Performance Score** | **`68 / 100`** *(range `68–83`)* | **`79 / 100`** *(range `77–90`)* | **+11 pts** |
| **First Contentful Paint (FCP)** | **`1.97 s`** *(range `1.51–2.53 s`)* | **`1.47 s`** *(range `1.46–1.50 s`)* | **-25.4%** |
| **Largest Contentful Paint (LCP)** | **`1.97 s`** *(range `1.51–2.53 s`)* | **`1.47 s`** *(range `1.46–1.50 s`)* | **-25.4%** |
| **Total Blocking Time (TBT)** | **`975 ms`** *(range `420–2,086 ms`)* | **`894 ms`** *(range `376–1,037 ms`)* | **-8.3%** |
| **Speed Index (SI)** | **`5.26 s`** *(range `5.14–5.28 s`)* | **`2.58 s`** *(range `2.55–3.13 s`)* | **-51.0%** |
| **Time to Interactive (TTI)** | **`4.12 s`** *(range `3.29–4.53 s`)* | **`3.32 s`** *(range `3.31–3.95 s`)* | **-19.4%** |
| **Total Byte Weight** | **`1,240 KiB`** / `1,269,517 B` *(range `1,269,517–1,270,137 B`)* | **`398 KiB`** / `407,300 B` *(range `407,298–407,923 B`)* | **-67.9%** |

*(Removing the `<video>` element mainly reduces transfer weight by `-67.9%` and cuts Speed Index by `-51.0%`, with a small `-8.3%` TBT change (`975 ms` -> `894 ms`). Per design requirements, the hero video design is kept intact.)*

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

### 2.3 Cold Mine Select Stage Trace (`scripts/trace_cold_mine_select.py`, `N=5` Runs)

Measured via Chrome DevTools Tracing (`devtools.timeline,v8.execute,blink.user_timing`) + `PerformanceResourceTiming` when clicking `Open Workspace` on Dongri Buzurg from `/?route=mine-selection` on single-origin `http://127.0.0.1:8000` (`CacheDisabled: true`):

| Stage (`N=5` Runs on `127.0.0.1:8000`) | Median | Range | Share / Notes |
|---|---|---|---|
| **Total Wall Time (`click` -> API + `2× rAF` Paint)** | **`1,005.1 ms`** | `928.3–1,930.7 ms` | End-to-end transition |
| **Chunk Download Span (4 lazy chunks, `314,978 B`)** | **`116.0 ms`** | `100.8–154.9 ms` | `11.5%` of total (`MineWorkspace`, `Beams`, `three`, `react-three-fiber`) |
| **JS Module Parse / Evaluate (`v8.evaluateModule`)** | **`23.2 ms`** | `22.1–33.2 ms` | `2.3%` of total |
| **API Round-Trip Span (6 parallel GET endpoints)** | **`52.1 ms`** | `40.4–431.3 ms` | `5.2%` of total (`0 OPTIONS` preflights) |
| **Layout / Style / Paint (`Layout`, `UpdateLayoutTree`, `Paint`)** | **`268.0 ms`** | `229.3–330.6 ms` | Dominant trace stage (alongside React + Three.js `FunctionCall`) |

*(Because chunk downloads account for only `116.0 ms` (`11.5%`) and do not dominate transition time, mine-card hover prefetch was intentionally omitted.)*

### 2.4 Client L1 Revisit, Preflight Elimination & What-If (Within-Script Results Only)

- **Client L1 Cold Switch vs Warm Revisit (`scripts/measure_browser_before.py`, `Chrome performance.now()`):** Cold switch `Dongri Buzurg -> Tirodi` = `243.30 ms` (`5` API requests) vs Warm L1 revisit `Tirodi -> Dongri Buzurg` = **`60.60 ms`** (`0` network requests, **`-75.1%`**).
- **Single-Origin `OPTIONS` Count (`scripts/smoke_crawl_and_single_origin.py`):** Serving built `frontend/dist` and `/api/v1` from `http://127.0.0.1:8000` eliminates cross-origin CORS preflights completely (**`0 OPTIONS`** requests fired vs `6 OPTIONS` cross-origin in `scripts/measure_cors_and_logging.py`).
- **What-If Rapid Slider Coalescing (`scripts/verify_phase2_browser.py`):** 5 slider changes within `75 ms` coalesced into **`1`** `POST /simulate` call via 250ms debounce + `AbortController` + monotonic `requestIdRef`.
- **Weather External Calls (`scripts/verify_phase2_browser.py`):** **`0`** calls to `api.openweathermap.org`; UI renders amber `Fallback Baseline (Offline)` badge when `!liveWeather?.isLive`.

---

## 3. Single-Origin Architecture, Security Hardening & Caching Guarantees

1. **Single-Origin Topology & Cache Headers (`backend/app/main.py`, `backend/app/core/config.py`):**
   - Registered `/api/v1/*` and `/static/*` (`NoCacheStaticFiles`) before mounting `SPADistStaticFiles(directory=settings.FRONTEND_DIST_DIR, html=True)` at `/` bound by default to `127.0.0.1:8000` (`start.ps1` / `scripts/start_server.py`), with `VITE_API_BASE_URL=/api/v1`.
   - Verified headers (`backend/tests/test_single_origin_headers.py`): `index.html` / SPA routes -> `no-cache`; content-hashed `/assets/index-*.js` -> `public, max-age=31536000, immutable`; unhashed `/assets/*.webp` & `/static/*` -> `no-cache` + `ETag`; missing `/api/*` -> `404` JSON.
2. **Backend In-Memory Caches & Async Isolation:**
   - **Workspace precomputation (`backend/app/services/workspace_service.py`):** Pre-computed per-mine ML payloads projected per request (`riskContributors` stripped for non-admins; `backend/tests/test_role_isolation.py`).
   - **Gemini adapter (`backend/app/services/gemini_service.py`):** Async `generate_text()` with SHA-256 `TTLCache(256, 3600)`, `asyncio.shield()` coalescing, `fallback_reason` (`"no_key"` | `"timeout"` | `"error"` | `None`), explicit non-Gemini labels, and no caching of fallbacks. Note: local `GEMINI_API_KEY` is unset and legacy `google-generativeai 0.8.6` lacks `thinking_config`; migrating to `google-genai` behind `generate_text()` is proposed once a key is provided.
   - **What-If LRU (`backend/app/api/v1/whatif.py`) & Weather LKG (`backend/app/services/weather_service.py`):** `LRUCache(512)` with `round_to_step()` input normalization; server-side `httpx.AsyncClient(timeout=3.0)` weather proxy with `_lkg_store` + offline baseline.
3. **Security Hardening (`deps.py`, `auth.py`, `config.py`, `prospectivity.py`, `reporting/routes.py`):**
   - Consolidated `deps.require_role` across all protected routes (`test_route_guards.py` + parity regression tests confirming `industry_viewer` gets `403` on all operational routes including `model-predict` while allowing only Gemini + industry reports, and identical decisions for all other roles).
   - `POST /api/v1/auth/login` sets `Cache-Control: no-store`.
   - `Settings.validate_runtime_security()` fails closed if `ENV != "local"` with default/empty `JWT_SECRET`.
   - `GET /api/v1/reports/{report_id}` and `GET /api/v1/reports/download/{report_id}` enforce auth, role/mine ownership, strict UUID validation (`400` on invalid UUID), `OUTPUT_DIR` path confinement, and off-event-loop `asyncio.to_thread(os.path.isfile, ...)` (returning `503` when PostgreSQL is offline).
4. **Client L1 Cache (`frontend/src/services/apiClient.ts`):** Role/user-isolated GET cache (`120s` TTL), request deduplication, non-admin skip on `/cause-analysis`, cleared on auth transitions and mutations.
5. **Redis (Phase 3):** Cancelled — single-process Uvicorn serves all stores in memory.

---

## 4. Verification Summary & Remaining Backlog

- **Multi-Role Playwright Smoke Crawl (`scripts/smoke_crawl_and_single_origin.py`):** Crawled `33` views/tabs (`public`, `admin`, `site_manager`, `industry_viewer`) on `127.0.0.1:8000` with **`0`** `4xx`/`5xx`, **`0`** console errors, **`0`** page errors, and **`0`** Material Symbol fallback text elements (`172`-icon subset); `0` leftover replaced `.png`/`.jpg`/`.mp4` refs in code.
- **Backend Pytest (`backend/tests/`):** All **`50` tests passed** (including `test_security_minipass.py`, `test_single_origin_headers.py`, `test_route_guards.py`, `test_role_isolation.py`, `test_gemini_async.py`, `test_phase2_features.py`).
- **Git Hygiene:** `git check-ignore -v env backend/.env` confirmed both are ignored; conflict-marker grep = `0` hits.
- **Remaining Auth Note (Out of Scope):** `GET /api/v1/auth/me` remains a public placeholder returning static instructions.
