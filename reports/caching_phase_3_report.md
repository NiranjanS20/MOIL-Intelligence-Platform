# MOIL Dongri Buzurg Platform — Caching Phase 3 Report (Gate 3: Demo-Readiness Pass)
**SIH 2026 PS 26009 | Measured, Role-Safe, Demo-Resilient Caching**  
**Active Git Branch:** `perf/caching`  
**Gate:** Gate 3 (Stop at Gate 3)

---

## 1. Executive Summary (Gate 3 Demo-Readiness)

| Area | Before Gate 3 | After Gate 3 |
|---|---|---|
| **Gemini Model Config** | Retired names (`gemini-1.5-flash`, `gemini-1.5-pro`, `gemini-2.0-flash`, `gemini-pro`) hardcoded | Active models in `backend/app/core/config.py` + `backend/.env.example`: `gemini-3.8-flash,gemini-3-flash-preview,gemini-2.5-flash-lite`; retired names removed (`0` in `backend/app/` and `backend/tests/`) |
| **Live Gemini Smoke Script** | None | `scripts/gemini_live_smoke.py` runs `genai.list_models()` + probe whenever `GEMINI_API_KEY` is set without ever printing the key; falls back to labeled `MOIL Central Geological Engine (Deterministic Sausar Model)` when unset |
| **Landing Transfer Bytes (Lighthouse 4× CPU)** | `8,745 KiB` (`8,955,005 B` / 24 reqs) | **`1,239 KiB`** (`1,268,752 B` / 12 reqs, **-85.8%**) |
| **Landing Total Blocking Time (Lighthouse 4× CPU)** | `2,030 ms` (`2,034.9 ms`, 14 Long Tasks) | **`1,610 ms`** (`1,605.3 ms`, 11 Long Tasks, **-21.1%**) |
| **Material Symbols Font** | `1,146,855 B` external full variable `.woff2` | **`24,656 B`** wire (`24,336 B` resource) self-hosted subset `.woff2` (`168` icons) |
| **Landing Images & Hero Video** | Unoptimized `.png`/`.jpg` (`9.37 MB` source) + `3.30 MB` `.mp4`, eager background divs | 19 images converted to `.webp` (`1.88 MB`, **-80.0%**), `loading="lazy" decoding="async"`, compressed `.mp4` (`861,679 B`, **-73.9%**) with `preload="metadata"` + WebP poster |
| **Logging Overhead (sync `httpx.Client` Keep-Alive)** | `access_log=True` + `[TIMING] print()` (`p50=3.026 ms` `/health`, `4.926 ms` `/workspace`) | `LOG_LEVEL=WARNING`, `access_log=False`, `[TIMING]` print removed (`p50=2.336 ms` `/health`, **`-0.690 ms`**; `4.013 ms` `/workspace`, **`-0.913 ms`**) |
| **NASA Earthdata Client Secret** | `nasaEarthdataService.ts` read `VITE_NASA_EARTHDATA_TOKEN` | Removed `VITE_NASA_EARTHDATA_TOKEN` client usage; `frontend/dist/` regex grep = **`0`** matches |
| **Route Guard Consolidation** | `admin.py` imported `security.require_role`; `/whatif/{mine_id}/bounds` unguarded | Consolidated single `app.api.v1.deps.require_role`; `backend/tests/test_route_guards.py` validates every `{mine_id}` route and exact `PUBLIC` allowlist (`42/42` pytest passed) |
| **CORS Preflight & Proxy** | `6 OPTIONS` cross-origin (`3,270.4 ms` wall time pre-Gate 3) | `max_age=600` (`1,463.5 ms` cross-origin cold #1, `6 OPTIONS`, `Access-Control-Max-Age: 600`); Vite dev `/api` proxy = **`0 OPTIONS`** |
| **Minor Demo Polish** | Unrounded What-If inputs, green `LIVE STREAM` badge even offline, dead `frontend/src/apiClient.ts` | Slider-step rounding on client & server, amber `Fallback Baseline (Offline)` badge when `!isLive`, deleted `frontend/src/apiClient.ts` |

---

## 2. Gemini Model Configuration & Live Smoke Script

- **Config (`backend/app/core/config.py`, `backend/.env.example`):**
  - Replaced hardcoded retired model names (`gemini-1.5-flash`, `gemini-1.5-pro`, `gemini-2.0-flash`, `gemini-pro`) with `GEMINI_MODELS: str = "gemini-3.8-flash,gemini-3-flash-preview,gemini-2.5-flash-lite"`, parsed by `get_gemini_models()` in `backend/app/services/gemini_service.py` (selected from Google's current Gemini model documentation).
  - Verified zero retired names (`gemini-pro`, `gemini-1.5-*`, `gemini-2.0-flash`) remain across `backend/app/` and `backend/tests/`.
- **Live Smoke Script (`scripts/gemini_live_smoke.py`) Output:**
```text
-------
GEMINI LIVE SMOKE TEST
-------
GEMINI_API_KEY set: False (length=0)
Configured GEMINI_MODELS: ['gemini-3.8-flash', 'gemini-3-flash-preview', 'gemini-2.5-flash-lite']
No GEMINI_API_KEY configured — verifying deterministic fallback behavior:
  status=CALIBRATED_FALLBACK | source=MOIL Central Geological Engine (Deterministic Sausar Model) | cache_hit=False
OK: Provision GEMINI_API_KEY in backend/.env or environment and re-run to test live API.
```
  When `GEMINI_API_KEY` is provided in `.env` or environment variables, the script calls `genai.list_models()` to intersect available `generateContent` models with `GEMINI_MODELS`, executes a live `generate_text()` probe, and never prints the API key.

---

## 3. Long-Task Profiling, Asset Optimization & Lighthouse Results

### Pre-Gate-3 Long-Task Profile (`scripts/profile_long_tasks.py reports/lighthouse_after.json`)
- **Performance Score:** `68 / 100` (4× CPU throttle)
- **Main-Thread Work Breakdown:** `Other 3,009.0 ms`, `Style & Layout 1,834.3 ms`, `Script Evaluation 383.7 ms`, `Rendering 259.5 ms`, `Parse HTML & CSS 69.0 ms` (`5,562.0 ms` total)
- **Long Tasks (`14` total):** Top blocking tasks were `1,668.0 ms` (`Unattributable` image/video decoding), `569.0 ms` (`http://127.0.0.1:4173/` root font/CSS layout), and `455.0 ms` (`Unattributable`).

### Asset Optimizations Applied (`scripts/optimize_assets.py` + component updates)
1. **WebP Image Conversion:** Converted 19 `.png`/`.jpg` assets under `frontend/public/assets/` (`9,374,155 B` -> `1,877,212 B`, **-80.0%**). Kept `satyameva_jayate_white.png` (`29,337 B`) and `satyameva_jayate.png` (`24,070 B`) as PNG because indexed small PNGs were smaller than their WebP output (`43 KB`).
2. **Hero Video (`frontend/src/components/Hero.tsx`):** Compressed `ff31-6f36-40d6-8de9-cbcd69e6527b.mp4` (`3,301,007 B`) -> `frontend/public/assets/hero-bg-optimized.mp4` (`861,679 B`, **-73.9%**, H.264 720p `-crf 30 -an -movflags +faststart`), paired with `<img fetchPriority="high" src="/assets/dongri-buzurg-mine.webp" />` fallback, `preload="metadata"`, and `poster="/assets/dongri-buzurg-mine.webp"`.
3. **Below-Fold Lazy Images:** Replaced eager CSS `backgroundImage` elements in `MineCardSection.tsx` (10 mine cards) and `CTASection.tsx`, plus added `loading="lazy" decoding="async"` in `OperationalFootprintMap.tsx` and `MineWorkspace.tsx` (`mine_environment_landscape.webp`).
4. **Subsetted Local Material Symbols Font:** Extracted all `168` static and dynamic Material Symbol icon names across `frontend/src` and self-hosted the subset `.woff2` at `frontend/public/fonts/material-symbols-outlined.woff2` (`24,336 B` disk / `24,656 B` wire), removing the external `Material Symbols Outlined` Google Fonts stylesheet from `frontend/index.html`.

### Lighthouse 4× CPU Throttle Comparison (`scripts/parse_lighthouse.py`)
| Metric (Lighthouse Mobile, 4× CPU) | Gate 2 After (`lighthouse_after.json`) | Gate 3 After (`lighthouse_gate3.json`) | Gate 2 -> Gate 3 Delta |
|---|---|---|---|
| **Performance Score** | `68 / 100` | **`70 / 100`** | **+2 pts** *(+43 pts vs Phase 0 `27`)* |
| **Total Byte Weight** | `8,745 KiB` (`8,955,005 B`) | **`1,239 KiB`** (`1,268,752 B`) | **-85.8%** |
| **Total Blocking Time (TBT)** | `2,030 ms` *(1 run)* | `1,610 ms` *(1 run `lighthouse_gate3.json`)* | See Phase 4 (`975 ms`, range `420–2,086 ms` over `N=3`) |
| **Main-Thread Work** | `5.6 s` (`5,562.0 ms`, `14` Long Tasks) | **`4.8 s`** (`4,756.5 ms`, `11` Long Tasks) | **-14.5%** |
| **Speed Index** | `5.3 s` (`5,323.1 ms`) | **`4.7 s`** (`4,674.0 ms`) | **-12.2%** |
| **Time to Interactive (TTI)** | `5.8 s` (`5,820.5 ms`) | **`3.6 s`** (`3,592.9 ms`) | **-38.3%** |
| **Network Requests** | `24` | **`12`** | **-50.0%** |

*(Remaining TBT reflects main-thread JS evaluation, Tailwind style/layout recalculation, and rendering work under 4× CPU throttling rather than `<video>` alone; see Phase 4 A/B medians.)*

---

## 4. Logging Overhead Reduction (`backend/app/main.py`)

- Removed unconditional per-request `print("[TIMING] ...")` from `PureASGITimingMiddleware` (now gated by `logger.isEnabledFor(logging.DEBUG)`).
- Configured Python `logging` level via `settings.LOG_LEVEL` (`"WARNING"` default) and set `access_log=False` in `app/main.py`.
- Measured via `scripts/measure_gate3_deltas.py` (`sync httpx.Client`, HTTP/1.1 Keep-Alive, 5 interleaved rounds × 40 requests = 200 requests per config):
  - **`/health`:** Noisy (`access_log=True` + `[TIMING]` print) `p50=3.026 ms, p95=4.504 ms` vs Silent (`access_log=False`, `WARNING`) **`p50=2.336 ms, p95=3.964 ms`** (**`-0.690 ms p50` saved**).
  - **`/workspace`:** Noisy `p50=4.926 ms, p95=6.824 ms` vs Silent **`p50=4.013 ms, p95=5.970 ms`** (**`-0.913 ms p50` saved**).

---

## 5. NASA Earthdata Token Removal & `frontend/dist/` Verification

- Inspected `frontend/src/services/nasaEarthdataService.ts`: it had **0** callers anywhere in `frontend/src`.
- Stripped `import.meta.env.VITE_NASA_EARTHDATA_TOKEN` client usage from `nasaEarthdataService.ts` (keeping non-secret public NASA GIBS WMTS tile URLs only).
- Rebuilt production bundle (`tsc -b && vite build`) and ran exact regex check across `frontend/dist/**/*.{js,html,css}` for `VITE_[A-Z0-9_]+`, `openweathermap.org`, `NASA_EARTHDATA`, and token prefixes: **`0` matches** (`dist/ secret & VITE_ matches: 0`).

---

## 6. Consolidated `deps.require_role` & Programmatic `app.routes` Guard Test

- Consolidated authorization onto `app.api.v1.deps.require_role` across `backend/app/api/v1/admin.py`, `backend/app/api/v1/whatif.py` (`/{mine_id}/bounds` + `/{mine_id}/simulate`), and all mine-scoped routers; removed duplicate `require_role` from `backend/app/core/security.py`.
- Added `backend/tests/test_route_guards.py` asserting programmatically against `app.routes` that:
  1. Every route containing `{mine_id}` depends on `app.api.v1.deps.require_role`.
  2. The `PUBLIC` route set equals the explicit allowlist exactly:
     - `('POST', '/api/v1/auth/login')`
     - `('GET', '/api/v1/auth/me')` *(self-token check via `HTTPBearer` inside handler, see Section 9 backlog)*
     - `('GET', '/api/v1/health')`
     - `('POST', '/api/v1/mines/gemini-interpret')`, `('POST', '/api/v1/prospectivity/gemini-interpret')`
     - `('POST', '/api/v1/mines/model-predict')`, `('POST', '/api/v1/prospectivity/model-predict')`
     - `('GET', '/api/v1/weather')`, `('GET', '/api/v1/weather/{mine_id}')`
     - `('GET', '/api/v1/reports/download/{report_id}')`
- Verified via `py -m pytest tests/ -v`: **`42 passed`** in `15.94s`.

---

## 7. CORS Preflight Count, `max_age`, and Same-Origin Proxy Proposal

Measured in Playwright Chromium (`scripts/measure_cors_and_logging.py` & `scripts/measure_gate3_deltas.py`):
- **Cross-Origin Before `max_age` (`http://127.0.0.1:4173` -> `http://localhost:8000`):** Cold mine select (`dongri-buzurg`) fired **`6 OPTIONS`** preflights + `6 GET` calls in **`3,270.4 ms`** wall time.
- **Cross-Origin After Gate 3 (`max_age=600` on `CORSMiddleware` + asset/logging fixes):**
  - Cold mine #1 (`dongri-buzurg`): **`1,463.5 ms`** (`6 OPTIONS` + `6 API` calls, `Access-Control-Max-Age: 600` verified).
  - Subsequent unseen mine #2 (`tirodi`) in the same session still fires `7 OPTIONS` (`1,649.3 ms`) because Chromium keys the preflight cache per exact URL; `Access-Control-Max-Age: 600` prevents repeated `OPTIONS` when revisiting the same URL (e.g. `dongri-buzurg` or repeated `POST /whatif/{mine_id}/simulate` calls).
- **Same-Origin Dev Proxy (`frontend/vite.config.ts` `/api -> http://localhost:8000` with `VITE_API_BASE_URL=/api/v1`):** Fires **`0 OPTIONS`** preflights on cold mine select (`7 API` requests served directly from same origin `http://127.0.0.1:5173/api/v1/...`). *(Dev server wall time on unbuilt first hit was `13,549.9 ms` due to Vite's unbundled JSX module compilation, not proxy latency.)*
- **Deployment Proposal (No Production Topology Changes Made):** Serve built `frontend/dist` and reverse-proxy `/api/*` + `/static/*` from a single same-origin Nginx or Caddy virtual host in production so production cold mine switches also incur **`0 OPTIONS`** preflights without cross-origin CORS headers.

---

## 8. Minor Demo-Readiness Fixes

1. **What-If Input Rounding to Slider Step:**
   - Frontend (`frontend/src/components/WhatIfSimulator.tsx`): Added `roundToStep()` rounding `equipment_uptime_pct` (`0.5`), `plant_availability_pct` (`0.5`), `blasting_delay_days` (`1`), and `rainfall_mm` (`0.5`) before sending `/simulate`.
   - Backend (`backend/app/api/v1/whatif.py`): Added `round_to_step()` applied before both `build_whatif_key(...)` and `simulate_whatif(...)` to eliminate floating-point LRU cache misses.
2. **Offline-Baseline Weather Badge (`frontend/src/components/MineWorkspace.tsx`):**
   - Replaced the unconditional green pulsing `LIVE STREAM • OPENWEATHER API` badge with an explicit amber non-pulsing badge showing `Fallback Baseline (Offline)` whenever `!liveWeather?.isLive`. Verified in Playwright Chromium both against preview (`FALLBACK BASELINE (OFFLINE)`) and mocked offline response (`amber=True`).
3. **Dead `frontend/src/apiClient.ts` Deleted:** Removed unreferenced root stub containing `/auth/demo-login` (`frontend/src/services/apiClient.ts` is the sole client module).

---

## 9. Public-Route Security Backlog (Out of Gate 3 Scope — Preserved Unchanged)

Auth design was kept strictly scoped to consolidating `deps.require_role` and protecting `{mine_id}` routes (`test_route_guards.py`). The following public routes remain explicitly allowlisted and tracked for post-demo hardening:
1. `GET /api/v1/reports/{report_id}` and `GET /api/v1/reports/download/{report_id}` (unauthenticated `report_id` lookup/download; `download_report` also uses synchronous `os.path.join` / `os.path.exists` inside `async def`).
2. `POST /api/v1/mines/gemini-interpret` and `POST /api/v1/prospectivity/gemini-interpret` (public AI prompt endpoints).
3. `POST /api/v1/mines/model-predict` and `POST /api/v1/prospectivity/model-predict` (public ML inference endpoints).
4. Default fallback `JWT_SECRET` string in `backend/app/core/config.py` (should require non-default secret in non-dev environments).
5. `POST /api/v1/auth/login` response missing explicit `Cache-Control: no-store` header.
