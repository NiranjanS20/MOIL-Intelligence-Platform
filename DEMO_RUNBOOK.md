# MOIL Digital Mine Portal — Demo Day Runbook

**Policy:** **NO `git merge`, `git rebase`, or `git checkout` on demo day.** Run directly from the verified single-origin release tag/branch (`demo-candidate-2` / `perf/caching` or fast-forwarded `main`) or restore cleanly from the off-repo git bundle.

---

## 1. Exact Start Command

Run from the repository root (`D:\Personal_Projects\SIH_26009`):

```powershell
.\start.ps1
```

Or directly via Python:

```powershell
$env:ENV = "local"
py scripts/start_server.py
```

- Sets `ENV=local` explicitly (outside `ENV=local`, the backend fails closed if the placeholder `JWT_SECRET` is active).
- Auto-rebuilds `frontend/dist` (`VITE_API_BASE_URL=/api/v1`) whenever `frontend/src/**`, `frontend/index.html`, `frontend/package.json`, or `frontend/vite.config.ts` is newer than `frontend/dist/index.html` (use `.\start.ps1 -Build` to force a rebuild).
- Serves API (`/api/v1/*`), raster/model static files (`/static/*`), and the built SPA (`/`) on a single origin **`http://127.0.0.1:8000`** with `LOG_LEVEL=WARNING` and uvicorn access logs disabled by default.

---

## 2. Pre-Demo Health Checks

Verify startup readiness with:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health | Format-List
```

Confirm all four readiness fields:

| Field | Expected Value (Demo Mode) | Meaning |
|---|---|---|
| `status` | `"ok"` | FastAPI app serving |
| `models_loaded` | `true` | Joblib / XGBoost models + SHAP TreeExplainer loaded in RAM |
| `data_loaded` | `true` | MCDR / shortfall / corrective-action CSV datasets loaded in RAM |
| `reports_available` | `false` *(or `true` if PostgreSQL online)* | Cached 30s DB probe (`SELECT 1`); controls report button state |
| `git_sha` | Short HEAD SHA (e.g. `2d68c7a` / final SHA) | Matches deployed commit |
| `build_time` | ISO-8601 UTC timestamp (`!= "unbuilt"`) | Timestamp of `frontend/dist/index.html` |

---

## 3. Warm-Up Route Per Role

Open `http://127.0.0.1:8000` in Chrome, sign in, and visit one warm-up route per role to populate browser asset cache and in-memory L1 GET cache:

| Role | Demo Credentials | Warm-Up Route |
|---|---|---|
| `admin` | `admin` / `admin123` | `http://127.0.0.1:8000/?route=admin-control-center` -> click into `/?route=workspace/dongri-buzurg` (open `Prospectivity` -> `Cross-Section` once to preload Plotly chunk) |
| `site_manager` | `sitemanager` / `site123` | `http://127.0.0.1:8000/?route=mine-selection` -> `Open Workspace` (`/?route=workspace/dongri-buzurg`) |
| `industry_viewer` | `industry` / `industry123` | `http://127.0.0.1:8000/?route=industry-viewer` |

*(Wait: remember to clear/logout between role switches or test each role in a fresh Incognito window so client L1 cache isolates cleanly per user.)*

---

## 4. Expected Degraded States (Offline / No-Key Demo Mode)

When running offline without optional external keys or PostgreSQL, these degraded indicators are intentional and verified:

1. **Gemini Geological Copilot (`POST /api/v1/{mines,prospectivity}/gemini-interpret`):**
   - When `GEMINI_API_KEY` is unset (or upstream times out/errors), responses are served with:
     - `source`: `"MOIL Central Geological Engine (Deterministic Sausar Model)"`
     - `status`: `"CALIBRATED_FALLBACK"`
     - `fallback_reason`: `"no_key"` (or `"timeout"` / `"error"`)
   - Fallback payloads are never cached and never labeled as Gemini output. Only `admin` and `site_manager` may call this route (`industry_viewer` receives `403`).
2. **Weather Telemetry (`GET /api/v1/weather/{mine_id}`):**
   - `WEATHER_ENABLED=False` by default (`0` outbound calls to `api.openweathermap.org`).
   - Returns deterministic offline station telemetry with `source: "MOIL Station Baseline (Offline)"` and UI badge `"Fallback Baseline (Offline)"`.
3. **PDF Reporting (`/api/v1/reports/*`):**
   - When PostgreSQL is offline, `/api/v1/health` returns `reports_available: false`.
   - All three Generate-report buttons (`AdminControlCenter` **Reports & Dossiers**, `MineWorkspace` header, `IndustryViewerDashboard` header) render **disabled** with tooltip `"Reporting needs the database (offline in demo mode)"`.
   - Direct `POST /api/v1/reports/...` calls return HTTP `503`. Legacy non-UUID `RPT-*` report IDs return HTTP `400`.

---

## 5. Emergency Restore from Off-Repo Git Bundle

If the working repository needs to be restored cleanly on another machine or directory:

```powershell
git clone D:\Personal_Projects\SIH_26009_perf_caching.bundle SIH_26009_restored
Set-Location SIH_26009_restored
git checkout demo-candidate-2
# Copy local backend/.env if custom secrets/keys are used
Set-Location frontend; npm ci; $env:VITE_API_BASE_URL="/api/v1"; npm run build
Set-Location ..; .\start.ps1
```
