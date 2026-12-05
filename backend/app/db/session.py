import asyncio
import os
import logging
import time
from dotenv import load_dotenv
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import SQLAlchemyError

# Load .env file explicitly so uvicorn picks up Supabase URL
load_dotenv()

logger = logging.getLogger(__name__)

# Get DATABASE_URL from environment, default to localhost for dev fallback
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/moil_db")

# Async engine with connection pooling settings and bounded connect timeout
engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    pool_size=20,
    max_overflow=10,
    pool_pre_ping=True,
    connect_args={"timeout": 2},
)

AsyncSessionLocal = sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False
)


async def get_db_session():
    """
    FastAPI Dependency for database sessions.
    Verifies connection readiness and returns clean HTTP 503 when PostgreSQL is unavailable.
    """
    async with AsyncSessionLocal() as session:
        try:
            await session.connection()
        except (OSError, TimeoutError, SQLAlchemyError) as exc:
            logger.warning(f"[DB] PostgreSQL unavailable: {type(exc).__name__}: {exc}")
            raise HTTPException(
                status_code=503,
                detail="Reporting database (PostgreSQL) is currently unavailable."
            )
        yield session


_REPORTS_PROBE_TTL_SEC = 30.0
_reports_probe_cache: tuple[float, bool] | None = None
_reports_probe_lock = asyncio.Lock()


async def check_reports_available(force: bool = False) -> bool:
    """
    Short-lived cached PostgreSQL readiness probe for /api/v1/health.
    Uses a single-flight lock and 1.5s timeout so /health never probes per request.
    """
    global _reports_probe_cache
    now = time.monotonic()
    if not force and _reports_probe_cache is not None:
        cached_at, cached_val = _reports_probe_cache
        if (now - cached_at) < _REPORTS_PROBE_TTL_SEC:
            return cached_val

    async with _reports_probe_lock:
        now = time.monotonic()
        if not force and _reports_probe_cache is not None:
            cached_at, cached_val = _reports_probe_cache
            if (now - cached_at) < _REPORTS_PROBE_TTL_SEC:
                return cached_val

        available = False
        try:
            async def _probe():
                async with AsyncSessionLocal() as session:
                    await session.execute(text("SELECT 1"))

            await asyncio.wait_for(_probe(), timeout=1.5)
            available = True
        except Exception:
            available = False

        _reports_probe_cache = (time.monotonic(), available)
        return available
