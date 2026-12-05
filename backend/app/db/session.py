import os
import logging
from dotenv import load_dotenv
from fastapi import HTTPException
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
