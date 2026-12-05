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

### 2.3 Cold Mine Select Stage Trace & Beams WebGL A/B (`scripts/trace_cold_mine_select.py`, `N=5` Each)

Measured via Chrome DevTools Tracing (`devtools.timeline,v8.execute,blink.user_timing`, **CPU throttle: `1×` unthrottled**, `CacheDisabled: true`) across `5` runs clicking `Open Workspace` on Dongri Buzurg from `/?route=mine-selection` on `http://127.0.0.1:8000`. Using a sweep-line disjoint partition on `CrRendererMain` across `[cold-select-start, cold-select-end]`, every run satisfies `scripting + rendering + painting + idle == 100%` of `total_wall_ms`:

| Stage (`CPU = 1× unthrottled`, `N=5` Runs) | Condition A: Baseline (Immediate `<Beams />`) | Condition B: A/B (Deferred `<Beams />`) |
|---|---|---|
| **Total Wall Time (`click` -> API + `2× rAF`)** | **`1,044.6 ms`** *(range `916.6–1,691.3 ms`)* | **`1,051.3 ms`** *(range `870.8–1,303.6 ms`, `+0.6%`)* |
| **Scripting (JS compile/eval/calls/timers/tasks)** | **`436.3 ms`** *(`41.4%` of median sum)* | **`198.5 ms`** *(`21.4%` of median sum)* |
| **Rendering (`UpdateLayoutTree`/`Layout`/`PrePaint`)** | **`268.4 ms`** *(`25.4%` of median sum)* | **`229.6 ms`** *(`24.8%` of median sum)* |
| **Painting (`Paint`/`CompositeLayers`/`Commit`)** | **`13.5 ms`** *(`1.3%` of median sum)* | **`13.6 ms`** *(`1.5%` of median sum)* |
| **Idle (async chunk/API wait & scheduler gaps)** | **`336.7 ms`** *(`31.9%` of median sum)* | **`484.7 ms`** *(`52.3%` of median sum)* |
| **Network: Lazy Chunks (`4` files, `~315 KB`)** | `116.1 ms` *(overlapped span)* | `211.1 ms` *(overlapped span)* |
| **Network: API Round-Trips (`6` parallel GETs)** | `37.4 ms` *(overlapped span)* | `104.0 ms` *(overlapped span)* |

*(Per-run stage sums match `100.0%` of each run's exact wall time; median column shares reflect shares of the sum of stage medians. Because deferring `<Beams />` past first paint reduced median scripting CPU time (`436.3 ms` -> `198.5 ms`) without reaching the `>= 15%` median total wall-time reduction threshold (`1,044.6 ms` -> `1,051.3 ms`), the temporary `<Beams />` deferral in `MineWorkspace.tsx` was reverted cleanly and chunk hover prefetch remains omitted.)*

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
3. **Security Hardening & Final Verification (`deps.py`, `auth.py`, `config.py`, `prospectivity.py`, `reporting/`):**
   - Consolidated `deps.require_role` across all protected routes (`test_route_guards.py`); restricted `POST /api/v1/{mines,prospectivity}/gemini-interpret` alongside `/model-predict` to `["admin", "site_manager"]` (`401` unauth, `200` `admin`/`site_manager`, `403` `industry_viewer`).
   - `POST /api/v1/auth/login` sets `Cache-Control: no-store`.
   - `Settings.ENV` defaults to `"production"` so default/empty `JWT_SECRET` fails closed at startup unless `ENV=local` (`start.ps1` and `scripts/start_server.py` set `ENV=local` explicitly).
   - **Frontend Caller Audit & Authenticated Report Downloads:** Audited `model-predict` (`0` frontend callers) and `reports/` (`AdminControlCenter.tsx`, `IndustryViewerDashboard.tsx`, `MineWorkspace.tsx` — switched from unauthenticated `window.open()` to `generateAndDownloadReport()` using Bearer-authenticated `fetch` + Blob download, displaying `[data-testid="report-status-banner"]` `"PDF reporting is unavailable in demo mode (PostgreSQL database offline)."` on `503`).
   - **Reports DB Check:** Verified PostgreSQL is unavailable in this environment (no local service/`psql`/`docker`, remote Supabase DNS unreachable) and confirmed `generated_reports.report_id` column type in `backend/app/models/reporting.py` and `cf51136d1430_init_db.py` is `sa.String()`.
   - **Launcher & Build Metadata:** `scripts/start_server.py` rebuilds `frontend/dist` automatically whenever `frontend/src/**`, `index.html`, `package.json`, or `vite.config.ts` is newer than `dist/index.html`, logs `git_sha` & `build_time`, and `/api/v1/health` exposes both fields.
4. **Client L1 Cache (`frontend/src/services/apiClient.ts`):** Role/user-isolated GET cache (`120s` TTL), request deduplication, non-admin skip on `/cause-analysis`, cleared on auth transitions and mutations.
5. **Redis (Phase 3):** Cancelled — single-process Uvicorn serves all stores in memory.

---

## 4. Verification Summary & Clean-Clone Check

- **Clean Clone Check (`%TEMP%\sih_clean_clone_check`, only `backend/.env` copied):** Caught a `TS6133` unused `apiPostRaw` import in `AdminControlCenter.tsx` (fixed in `559fde9`), after which `npm ci`, `tsc -b && vite build`, `50` backend `pytest` tests, `start_server.py`, and the `33`-view smoke crawl all passed cleanly.
- **Gitignore & Ignored Runtime Files (`git status --ignored --short`):** Replaced broad `*.json` ignore with targeted `reports/*.json`, `reports/lighthouse_*.json`, `reports/lh_ab_*.json`, `data/meta/*.json`, untracked `frontend/tsconfig.app.tsbuildinfo`, and verified optional ignored `data/processed/*` (`chikla`/`gumgaon` CSVs & `.pkl`/`.json`) skip gracefully at startup while `backend/.env` holds local env config.
- **Multi-Role Playwright Smoke Crawl (`scripts/smoke_crawl_and_single_origin.py`):** Crawled `33` views/tabs (`public`, `admin`, `site_manager`, `industry_viewer`) on `127.0.0.1:8000` with **`0`** `4xx`/`5xx`, **`0`** console errors, **`0`** page errors, **`0`** Material Symbol fallback text elements (`172`-icon subset), `0` leftover replaced `.png`/`.jpg`/`.mp4` refs, verified `/api/v1/health` `git_sha`+`build_time`, `/model-predict` + `/gemini-interpret` RBAC (`401`/`200`/`403`), and verified `HTTP 503` -> `"unavailable in demo mode"` banner across all 3 reporting UIs.
- **Backend Pytest (`backend/tests/`):** All **`50` tests passed** (including `test_security_minipass.py`, `test_single_origin_headers.py`, `test_route_guards.py`, `test_role_isolation.py`, `test_gemini_async.py`, `test_phase2_features.py`).
- **Remaining Auth Note (Out of Scope):** `GET /api/v1/auth/me` remains a public placeholder returning static instructions.
