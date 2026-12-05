from datetime import datetime, timezone
import os
import subprocess
from functools import lru_cache
from fastapi import APIRouter

from app.core.config import settings
from app.db.session import check_reports_available
from app.services.model_registry import model_registry
from app.services.data_registry import data_registry

router = APIRouter()


@lru_cache(maxsize=1)
def get_git_sha() -> str:
    env_sha = os.getenv("GIT_SHA", "").strip()
    if env_sha:
        return env_sha
    try:
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../.."))
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=repo_root,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
        ).strip() or "unknown"
    except Exception:
        return "unknown"


def get_build_time() -> str:
    env_bt = os.getenv("BUILD_TIME", "").strip()
    if env_bt:
        return env_bt
    dist_index = os.path.join(settings.FRONTEND_DIST_DIR, "index.html")
    if os.path.isfile(dist_index):
        return datetime.fromtimestamp(os.path.getmtime(dist_index), tz=timezone.utc).isoformat()
    return "unbuilt"


@router.get("/health")
async def health_check():
    reports_available = await check_reports_available()
    return {
        "status": "ok",
        "models_loaded": model_registry.is_loaded,
        "data_loaded": data_registry.is_loaded,
        "reports_available": reports_available,
        "git_sha": get_git_sha(),
        "build_time": get_build_time(),
    }
