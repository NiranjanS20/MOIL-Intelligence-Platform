# MOIL Dongri Buzurg Platform — Caching Phase 2 Report
**SIH 2026 PS 26009 | Measured, Role-Safe, Demo-Resilient Caching**  
**Active Git Branch:** `perf/caching`  
**Gate:** Gate 2 (Stop at Gate 2)

---

## 1. Executive Summary

Phase 2 delivered targeted bundle code-splitting, adapter-backed Gemini prompt caching, race-free What-If simulation requests, backend-only weather proxying with Last-Known-Good (LKG) resilience, and clean `503 Service Unavailable` degradation when PostgreSQL is offline:

| Area | Before Phase 2 | After Phase 2 |
|---|---|---|
| **Initial JS Bundle (`dist/assets/index-*.js`)** | `8,884.23 kB` raw (`2,588,472 B` wire gzipped) | `401.50 kB` raw (`119,690 B` wire gzipped, **-95.4%**) |
| **Lighthouse Score (4× CPU Throttle)** | **27 / 100** | **68 / 100** (+41 pts) |
| **First Contentful Paint / LCP (4× Throttle)** | **14.3 s / 14.3 s** | **1.5 s / 1.5 s** (-89.5%) |
| **Speed Index / TTI (4× Throttle)** | **19.2 s / 37.3 s** | **5.3 s / 5.8 s** (-72.4% / -84.5%) |
| **JS Bootup Time (4× Throttle)** | **4.1 s** (`4,270.0 ms` main bundle) | **0.4 s** (`582.0 ms` main chunk, **-90.2%**) |
| **Unused JS Audit (4× Throttle)** | **1,840 KiB** | **49 KiB** (-97.3%) |
| **Gemini Caching & Coalescing** | Uncached per call | `generate_text()` adapter: SHA-256 key, `TTLCache(256, 3600s)`, in-flight coalescing, fallback uncached |
| **What-If Concurrency** | Debounce + abort, no sequence guard | Debounce + `AbortController` + monotonic `requestIdRef` + bounded server `LRUCache(512)` |
| **Weather Telemetry** | Browser direct OpenWeatherMap + `VITE_OPENWEATHER_API_KEY` | Backend-only proxy (`/api/v1/weather/{mine_id}`) + LKG cache + offline baseline (`0` browser OWM calls) |
| **PostgreSQL Down on Reports** | Raw unhandled `500 INTERNAL_SERVER_ERROR` | Clean HTTP **`503 Service Unavailable`** with JSON detail |
| **Phase 3 (Redis)** | Cancelled for now | Architecture documented only (zero Redis code added) |

---

## 2. Bundle Visualizer & Code-Splitting Results

### Pre-Split Module Composition (Vite 8 / Rolldown Bundle Analysis)
Measured from the `8,884.23 kB` single-bundle baseline (`renderedLength` before minification):
- `plotly.js-dist-min`: `6,644,568 B`
- `echarts` + `zrender`: `1,983,183 B` + `464,465 B` (`2,447,648 B`)
- `three` + `@react-three`: `1,195,888 B` + `238,774 B` (`1,434,662 B`)
- `app-src`: `1,346,919 B`
- `maplibre-gl`: `1,281,569 B`
- `react-dom` + `react` + `scheduler`: `485,484 B`
- `framer-motion` + `motion-dom` + `motion-utils`: `273,289 B`

### Code-Splitting Strategy (`React.lazy` + `<Suspense>`)
1. **Route-Level (`frontend/src/App.tsx`):** Lazy-loaded `LoginPage`, `MineSelectionPage`, `MineWorkspace`, `IndustryViewerDashboard`, and `AdminControlCenter`.
2. **ECharts & Three.js by View (`MineWorkspace.tsx`, `PortfolioView.tsx`, `WhatIfSimulator.tsx`):** Lazy-loaded `Beams`, `ColorBends`, `ProductionForecastEChart`, `FeatureImportanceEChart`, `BlastingDelayHistogramEChart`, `SiteProductionPulseEChart`, `WhatIfSensitivityEChart`, `ProspectivityView`, `WhatIfSimulator`, `PortfolioView`, `CustomerView`.
3. **Prospectivity & On-Demand Plotly (`ProspectivityView.tsx`):** Lazy-loaded `Silk`, `MapLibreProspectivityCanvas`, and conditionally mounted `CrossSectionDrawer` (`{crossSectionDrawerOpen && <Suspense><CrossSectionDrawer ... /></Suspense>}`) so Plotly (`4,642.33 kB` raw / `1,405,299 B` wire) is never fetched until the user clicks to open the cross-section drawer.

### Post-Split Chunk Build Output (`tsc -b && vite build`)
```
dist/index.html                                           1.38 kB │ gzip:     0.71 kB
dist/assets/MapLibreProspectivityCanvas-B8-mEBLf.css     82.96 kB │ gzip:    10.72 kB
dist/assets/index-JJNmgr9B.css                          327.17 kB │ gzip:    44.98 kB
dist/assets/index-BFn8N53E.js                           401.50 kB │ gzip:   120.28 kB
dist/assets/MineWorkspace-4VFZ1sHO.js                   291.93 kB │ gzip:    77.70 kB
dist/assets/AdminControlCenter-BWPK96xv.js              116.34 kB │ gzip:    24.72 kB
dist/assets/IndustryViewerDashboard-Ehe4Pw1f.js         110.62 kB │ gzip:    22.54 kB
dist/assets/three.module-uaOmQr5e.js                    724.37 kB │ gzip:   184.54 kB
dist/assets/react-three-fiber.esm-DSJntySn.js           155.94 kB │ gzip:    49.59 kB
dist/assets/MapLibreProspectivityCanvas-D6sANMMW.js   1,064.17 kB │ gzip:   287.08 kB
dist/assets/echarts-I5F_io0g.js                       1,117.97 kB │ gzip:   370.88 kB
dist/assets/CrossSectionDrawer-CGNrdEfP.js            4,642.33 kB │ gzip: 1,416.49 kB
```

### Chrome CDP On-Demand Verification (`scripts/verify_phase2_browser.py`)
```
1. AFTER CODE-SPLITTING: LANDING PAGE FIRST LOAD
   Total Requests: 24 | Total Transferred: 8,955,138 B (8.54 MB)
   JS Transferred on Landing: 120,727 B (117.9 KB) across 2 chunk(s)
        119,690 B | /assets/index-BFn8N53E.js
          1,037 B | /assets/rolldown-runtime-hePW80VL.js

3. PROSPECTIVITY TAB ON-DEMAND CHUNKS (Before opening Cross-Section Drawer):
        285,107 B | /assets/MapLibreProspectivityCanvas-D6sANMMW.js
          8,228 B | /assets/ProspectivityView-CavyXaai.js
          1,842 B | /assets/Silk-BmyxI_5D.js

4. CROSS-SECTION DRAWER OPENED (Plotly lazy-loaded on demand):
      1,405,299 B | /assets/CrossSectionDrawer-CGNrdEfP.js
```

### Lighthouse 4× CPU Throttle Comparison (`scripts/parse_lighthouse.py`)
| Metric | Before (`lighthouse_before.json`) | After (`lighthouse_after.json`) | Delta |
|---|---|---|---|
| **Performance Score** | `27 / 100` | `68 / 100` | **+41 pts** |
| **FCP** | `14.3 s` | `1.5 s` | **-89.5%** |
| **LCP** | `14.3 s` | `1.5 s` | **-89.5%** |
| **Speed Index** | `19.2 s` | `5.3 s` | **-72.4%** |
| **TTI (Interactive)** | `37.3 s` | `5.8 s` | **-84.5%** |
| **TBT** | `2,140 ms` | `2,030 ms` | -5.1% |
| **Bootup Time** | `4.1 s` | `0.4 s` | **-90.2%** |
| **Unused JS** | `1,840 KiB` | `49 KiB` | **-97.3%** |
| **Total Byte Weight** | `11,165 KiB` | `8,745 KiB` | -21.7% |

*(Remaining TBT / Total Byte Weight on landing is dominated by the `3.30 MB` hero `.mp4`, `1.15 MB` Material Symbols font, and unoptimized `.png`/`.jpg` imagery, outside JS code-splitting scope.)*

---

## 3. Gemini Prompt Caching Behind `generate_text()` Adapter

- **File:** `backend/app/services/gemini_service.py` + `backend/app/api/v1/prospectivity.py`
- **Adapter Signature:** `async def generate_text(prompt: str, *, model_names: Optional[List[str]] = None, temperature: float = 0.2, timeout_s: float = 5.0) -> Dict[str, Any]`
- **Canonical Key Builder:** `build_gemini_cache_key` computes SHA-256 over `model_names | temperature | whitespace-normalized prompt`.
- **Bounded Immutable Cache & Coalescing:** `TTLCache(maxsize=256, ttl=3600)` stores immutable result snapshots; `_inflight_futures` coalesces concurrent identical requests via `asyncio.shield()`. Responses attach `cache_hit`, `as_of`, and real `latency_ms` at return time without mutating cached objects. Fallback responses are never cached.
- **SDK Migration Decision:** Because `GEMINI_API_KEY` is unconfigured in local `.env` / OS environment (`len=0`), live verification against Google endpoints could not run; therefore, keeping `google-generativeai` isolated behind `generate_text()` and migrating to `google-genai` **after the demo** prevents unverified live-API breakage while keeping the swap single-file.

---

## 4. What-If Simulator Hardening & Optional Server LRU

- **Client (`frontend/src/components/WhatIfSimulator.tsx`):**
  - 250ms debounce with unmount timer & abort cleanup.
  - Stale-request cancellation via `AbortController` passed through `apiPost(..., { preserveCache: true })`.
  - Monotonic `requestIdRef` sequence counter ensuring late/out-of-order responses never overwrite newer slider state (`if (reqId === requestIdRef.current)`).
  - Verified in Playwright: 5 rapid slider changes within 75ms coalesced to `1` `/simulate` call.
- **Server (`backend/app/api/v1/whatif.py`):**
  - Bounded `LRUCache(maxsize=512)` keyed explicitly by `build_whatif_key` `(mine_id, eq, pl, bl, ra, tgt)`. Returns a fresh copy with `cache_hit: bool` and real `inference_time_ms` without mutating cached entries.

---

## 5. Backend-Only Weather Proxy with Last-Known-Good (LKG)

- **Backend (`backend/app/services/weather_service.py`, `backend/app/api/v1/weather.py`):**
  - Mounted `/api/v1/weather` and `/api/v1/weather/{mine_id}` in `backend/app/api/v1/router.py`.
  - Uses `httpx.AsyncClient(timeout=3.0)` ONLY when `WEATHER_ENABLED=True` and `OPENWEATHER_API_KEY` is configured.
  - Maintains `_lkg_store` + `_fresh_until` (300s TTL): serves fresh cache when warm, updates LKG on upstream HTTP 200, degrades gracefully to LKG (`isLive: False, stale: True, source: "Last-Known-Good Cache"`) on upstream timeout/error, or deterministic baseline (`source: "MOIL Station Baseline (Offline)"`) when offline.
- **Frontend (`frontend/src/services/weatherService.ts`):**
  - Removed `https://api.openweathermap.org` URL and `import.meta.env.VITE_OPENWEATHER_API_KEY` completely. Calls `/api/v1/weather/{mineId}` with a 4s `AbortController`.
  - Verified in Playwright (`verify_phase2_browser.py`): `0` browser calls to `openweathermap.org`, `/api/v1/weather/dongri-buzurg` returned HTTP 200 cleanly.

---

## 6. Reporting Endpoints Clean `503 Service Unavailable`

- **File:** `backend/app/db/session.py`
- Configured `connect_args={"timeout": 2}` on `create_async_engine`, and added explicit connection verification (`await session.connection()`) wrapped in `try / except (OSError, TimeoutError, SQLAlchemyError)` raising `HTTPException(status_code=503, detail="Reporting database (PostgreSQL) is currently unavailable.")`.
- Verified by pytest (`test_reports_return_clean_503_when_postgres_down`): `GET /api/v1/reports/...`, `POST /api/v1/reports/admin/...`, `POST /api/v1/reports/industry`, and `PATCH /api/v1/reports/.../archive` all return HTTP `503` cleanly when PostgreSQL is offline.

---

## 7. Full Verification Output

### Backend Pytest (`py -m pytest tests/ -v`)
```
tests/test_gemini_async.py::test_health_p95_while_gemini_in_flight[asyncio] PASSED [  2%]
tests/test_no_silent_fallback.py::TestNoSilentFallback::test_tirodi_no_silent_fallback PASSED [  4%]
tests/test_phase2_features.py::test_gemini_adapter_caching_and_coalescing[asyncio] PASSED [  7%]
tests/test_phase2_features.py::test_gemini_fallback_not_cached_and_explicit_source[asyncio] PASSED [  9%]
tests/test_phase2_features.py::test_weather_endpoint_offline_and_lkg_fallback PASSED [ 12%]
tests/test_phase2_features.py::test_reports_return_clean_503_when_postgres_down PASSED [ 14%]
... (20 test_role_isolation.py cases) PASSED ...
... (11 test_routes.py cases) PASSED ...
... (4 test_whatif.py cases) PASSED ...
------- 41 passed, 207 warnings in 15.88s ======================
```

### Browser E2E Verification (`py scripts/verify_phase2_browser.py`)
```
1. AFTER CODE-SPLITTING: LANDING PAGE FIRST LOAD -> JS 120,727 B (117.9 KB) across 2 chunks
2. WEATHER BACKEND PROXY VERIFIED: 0 direct calls to openweathermap.org; /api/v1/weather/* returned 200.
3. PROSPECTIVITY TAB ON-DEMAND CHUNKS -> MapLibre (285,107 B), Silk (1,842 B); CrossSectionDrawer NOT loaded.
4. CROSS-SECTION DRAWER OPENED -> CrossSectionDrawer (1,405,299 B) loaded on demand; explicit non-Gemini fallback source verified.
5. WHAT-IF DEBOUNCE CHECK -> 5 rapid slider changes (within 75ms) triggered 1 simulate call(s).
6. SITE MANAGER UI RESTRICTED STATE -> PASSED (explicit 'Restricted — Admin Access Required').
```

---

## 8. Phase 3 (Redis) Design Specification (Cancelled for Implementation — Design Only)

Per user directive, Phase 3 is cancelled for implementation and documented strictly as a reference architecture conforming to Section 0.1 constraints:

1. **Scope & Opt-In Default:**
   - Strictly **optional and default OFF** (`REDIS_ENABLED: bool = False`).
   - **Never used for static precomputed workspace data** (`_workspace_cache` remains precomputed immutable Python memory per worker). Redis only backs **shared ephemeral/dynamic state across multi-worker deployments**:
     - Gemini interpretation cache (`gemini:v{gen}:{sha256}`, TTL 3600s)
     - Weather LKG & fresh state (`weather:v{gen}:{mine_id}`, fresh 300s / LKG 86400s)
     - Multi-worker invalidation / generation counter (`cache:gen:workspace`, `cache:gen:reports`)
2. **Invalidation Strategy (No Tag Sets):**
   - **Generation-based invalidation** (`INCR cache:gen:{domain}`) embedded directly in every Redis key rather than Redis `SADD` tag sets (prevents silent misses when tag sets are evicted under LRU memory pressure).
   - Process-local L1 caches pair short TTLs (<=120s) with generation prefixes rather than per-process `.clear()` across workers.
3. **Startup & Resilience Rules:**
   - **No `PING` or network I/O before `yield` in FastAPI `lifespan`.** Connect lazily on first request or via a background health probe after `yield` stored on `app.state.redis_task` and cancelled cleanly on shutdown.
   - Circuit-breaker / bounded async timeout (`<= 100 ms` via `redis.asyncio`): on any Redis failure or timeout, fall back seamlessly to local L1 / compute without blocking or returning HTTP 500.
4. **Deployment & Secret Hygiene:**
   - Password provided strictly via Docker secret file or runtime `.env` (`REDIS_PASSWORD`), **never committed in `docker-compose.yml`**.
   - Redis placed on an **internal Docker bridge network only** with **no published host port (`6379`)**.

---

**STATUS: STOPPING AT GATE 2. Awaiting user review of revised Gate 1 Errata and Phase 2 Report.**
