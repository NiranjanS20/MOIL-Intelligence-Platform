import asyncio
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings
from app.services.model_registry import model_registry
from app.services.data_registry import data_registry
from app.services.weather_service import fetch_current_weather, seed_lkg_weather
from app.api.v1.router import api_router

# Configure structured logging at WARNING by default (eliminates per-request stdout overhead)
_log_level = getattr(logging, settings.LOG_LEVEL.upper(), logging.WARNING)
logging.basicConfig(level=_log_level, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("app.main")
logger.setLevel(_log_level)


# --- Weather background loop (only runs if WEATHER_ENABLED=True) ---
async def weather_background_loop():
    """
    Periodically fetches weather data in the background and seeds LKG cache.
    Uses httpx.AsyncClient — no OS threads spawned, no zombie-thread risk.
    Runs entirely within the event loop.
    """
    while True:
        try:
            data = await fetch_current_weather()
            if data:
                seed_lkg_weather("dongri-buzurg", data)
                weather_background_loop._latest = data
        except asyncio.CancelledError:
            raise  # propagate cancellation cleanly
        except Exception as e:
            logger.warning("[WEATHER] Background loop error: %s", e)
        await asyncio.sleep(300)  # refresh every 5 minutes

weather_background_loop._latest = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_runtime_security()
    # --- STARTUP: Local disk reads only (fast, deterministic) ---
    model_registry.verify_artifacts()
    data_registry.verify_artifacts()

    model_registry.load_models()
    data_registry.load_data()

    from app.services.workspace_service import precompute_workspace_data
    precompute_workspace_data()

    from app.db.session import check_reports_available
    await check_reports_available()

    if settings.WEATHER_ENABLED:
        app.state.weather_task = asyncio.create_task(weather_background_loop())
        logger.info("[WEATHER] Background fetch task scheduled (WEATHER_ENABLED=True).")
    else:
        logger.info("[WEATHER] Disabled (WEATHER_ENABLED=False). Server starts without network dependency.")

    yield

    # --- SHUTDOWN ---
    if hasattr(app.state, "weather_task"):
        app.state.weather_task.cancel()
        try:
            await app.state.weather_task
        except asyncio.CancelledError:
            pass


# --- Pure ASGI Timing & Header Middleware ---
class PureASGITimingMiddleware:
    """
    Pure ASGI timing and cache-header middleware.
    Avoids Starlette BaseHTTPMiddleware async-generator overhead and uses
    logger.debug() (suppressed at default WARNING level) instead of per-request print().
    Injects:
    - X-Response-Time-Ms on all responses
    - Cache-Control: private, no-cache on all /api/ responses (role safety)
    """
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = time.perf_counter()

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                duration_ms = (time.perf_counter() - start) * 1000
                raw_headers = list(message.get("headers", []))

                raw_headers.append((b"x-response-time-ms", f"{duration_ms:.1f}".encode("latin1")))

                path = scope.get("path", "")
                if path.startswith("/api/"):
                    header_names = [h[0].lower() for h in raw_headers]
                    if b"cache-control" not in header_names:
                        raw_headers.append((b"cache-control", b"private, no-cache"))

                message["headers"] = raw_headers
                if logger.isEnabledFor(logging.DEBUG):
                    logger.debug("[TIMING] %s %s -> %.1fms", scope.get("method"), path, duration_ms)
            await send(message)

        await self.app(scope, receive, send_wrapper)


# --- Static Files with ETag Revalidation ---
class NoCacheStaticFiles(StaticFiles):
    """
    Serves static assets with 'Cache-Control: no-cache' so clients always
    revalidate with ETag / 304 Not Modified.
    """
    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


_HASHED_ASSET_RE = re.compile(r"^assets/.*-[A-Za-z0-9_-]{8}\.[A-Za-z0-9]+$")
_STATIC_EXT_RE = re.compile(r"\.[A-Za-z0-9]{1,8}$")


class SPADistStaticFiles(StaticFiles):
    """
    Serves Vite production build (frontend/dist) from FastAPI on a single origin
    after /api/v1 and /static routes:
    - Missing /api/* paths return 404 JSON (never index.html).
    - index.html and SPA client routes return 'Cache-Control: no-cache'.
    - Content-hashed /assets/* chunks return 'public, max-age=31536000, immutable'.
    - Other unhashed files return 'Cache-Control: no-cache' + ETag.
    """
    async def get_response(self, path: str, scope):
        norm = path.replace("\\", "/").lstrip("/")
        if norm == "api" or norm.startswith("api/") or norm == "static" or norm.startswith("static/"):
            raise StarletteHTTPException(status_code=404, detail="Not Found")

        try:
            response = await super().get_response(path, scope)
            served_path = "index.html" if norm in ("", ".") else norm
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or _STATIC_EXT_RE.search(norm):
                raise
            # SPA client-side route fallback
            response = await super().get_response("index.html", scope)
            served_path = "index.html"

        if served_path == "index.html" or served_path.endswith("/index.html"):
            response.headers["Cache-Control"] = "no-cache"
        elif _HASHED_ASSET_RE.match(served_path):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response


app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Dongri Buzurg Prospectivity & Forecasting API",
    version="2.0.0",
    lifespan=lifespan
)

# --- Middleware Stack ---

# 1. Pure ASGI Timing & Header Injection (outermost)
app.add_middleware(PureASGITimingMiddleware)

# 2. CORS with preflight caching (max_age=600s)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:[0-9]+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    max_age=600,
)

# 3. GZip compression for large payloads (geojson, time-series arrays)
app.add_middleware(GZipMiddleware, minimum_size=1000)

# Static files for heatmap images etc.
if os.path.isdir(settings.DATA_DIR):
    app.mount("/static", NoCacheStaticFiles(directory=settings.DATA_DIR), name="static")


# Global Exception Handler
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("[ERROR] %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": str(exc)
            }
        }
    )


# Include routers (registered BEFORE static SPA mount)
app.include_router(api_router, prefix="/api/v1")

# Single-origin frontend/dist mount + SPA fallback
if os.path.isdir(settings.FRONTEND_DIST_DIR):
    app.mount("/", SPADistStaticFiles(directory=settings.FRONTEND_DIST_DIR, html=True), name="spa")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        access_log=False,
        log_level=settings.LOG_LEVEL.lower(),
    )
