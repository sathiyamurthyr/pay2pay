import asyncio
import uuid
from typing import Any, AsyncGenerator, Dict

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import settings

_is_sqlite = settings.DATABASE_URL.startswith("sqlite")
_is_supabase_pooler = ":6543/" in settings.DATABASE_URL
_use_null_pool = bool(settings.DB_USE_NULL_POOL or _is_supabase_pooler)

if _is_sqlite:
    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )
elif _use_null_pool:
    # External transaction pooler (e.g. PgBouncer / Supabase :6543) manages pooling
    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,
        future=True,
        poolclass=NullPool,
        connect_args={
            "statement_cache_size": 0,
            "prepared_statement_cache_size": 0,
            "command_timeout": settings.DB_COMMAND_TIMEOUT,
            "prepared_statement_name_func": lambda: f"__asyncpg_{uuid.uuid4().hex}__",
        },
    )
else:
    # Bounded async connection pool preventing connection churn and DB exhaustion
    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,
        future=True,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_POOL_RECYCLE,
        pool_pre_ping=True,
        connect_args={
            "statement_cache_size": 0,
            "prepared_statement_cache_size": 0,
            "command_timeout": settings.DB_COMMAND_TIMEOUT,
            "prepared_statement_name_func": lambda: f"__asyncpg_{uuid.uuid4().hex}__",
        },
    )


AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def check_db_health(timeout_sec: float = 2.5) -> bool:
    """Executes lightweight SELECT 1 health probe with bounded timeout."""
    try:
        async def _probe():
            async with AsyncSessionLocal() as s:
                await s.execute(text("SELECT 1"))
        await asyncio.wait_for(_probe(), timeout=timeout_sec)
        return True
    except Exception:
        return False


def get_db_pool_stats() -> Dict[str, Any]:
    pool = engine.pool
    stats: Dict[str, Any] = {
        "pool_class": type(pool).__name__,
        "is_sqlite": _is_sqlite,
        "external_pooler": _use_null_pool,
    }
    for attr in ("size", "checkedin", "checkedout", "overflow"):
        fn = getattr(pool, attr, None)
        if callable(fn):
            try:
                stats[attr] = fn()
            except Exception:
                pass
    return stats
