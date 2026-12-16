import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings


class Base(DeclarativeBase):
    """SQLAlchemy declarative base for all CLOUDPULSE ORM models."""


def is_neon_pooled_url(dsn: str) -> bool:
    """Return True when the PostgreSQL host is a PgBouncer pooled endpoint (e.g. Neon -pooler)."""
    try:
        host = (make_url(dsn).host or "").lower()
    except Exception:
        return False
    return "-pooler" in host


def prepare_asyncpg_connection(
    dsn: str,
    *,
    statement_cache_size: int | None = None,
) -> tuple[str, dict[str, Any]]:
    """Normalize libpq TLS parameters and PgBouncer statement cache flags for asyncpg."""
    url = make_url(dsn)
    if not url.drivername.startswith("postgresql+asyncpg"):
        return dsn, {}

    query = dict(url.query)
    connect_args: dict[str, Any] = {}

    sslmode = query.pop("sslmode", None)
    channel_binding = query.pop("channel_binding", None)
    if "ssl" not in query:
        if isinstance(sslmode, str) and sslmode.strip():
            mode = sslmode.strip().lower()
            connect_args["ssl"] = False if mode == "disable" else mode
        elif channel_binding:
            connect_args["ssl"] = "require"

    if statement_cache_size is not None:
        connect_args["statement_cache_size"] = statement_cache_size
    elif is_neon_pooled_url(dsn):
        # PgBouncer transaction pooling multiplexes backends; disable asyncpg's prepared cache.
        connect_args["statement_cache_size"] = 0

    clean_dsn = url.set(query=query).render_as_string(hide_password=False)
    return clean_dsn, connect_args


def build_async_engine(settings: Settings) -> AsyncEngine:
    """Create the runtime SQLAlchemy AsyncEngine honoring pooling and PgBouncer safety rules."""
    clean_dsn, connect_args = prepare_asyncpg_connection(
        settings.database_url,
        statement_cache_size=settings.db_statement_cache_size,
    )
    if settings.environment == "test" or settings.db_use_null_pool:
        return create_async_engine(clean_dsn, poolclass=NullPool, connect_args=connect_args)
    return create_async_engine(
        clean_dsn,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
        pool_recycle=settings.db_pool_recycle_seconds,
        connect_args=connect_args,
    )


def _build_engine() -> AsyncEngine:
    return build_async_engine(get_settings())


engine: AsyncEngine = _build_engine()
AsyncSessionFactory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def set_tenant_context(session: AsyncSession, organization_id: uuid.UUID) -> None:
    """Bind transaction-local RLS tenant context safely under connection pooling."""
    await session.execute(
        text("SELECT set_config('app.current_tenant_id', :org_id, true)"),
        {"org_id": str(organization_id)},
    )


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """Yield an async database session inside an explicit transaction boundary."""
    async with AsyncSessionFactory() as session:
        try:
            yield session
            if session.in_transaction():
                await session.commit()
        except Exception:
            if session.in_transaction():
                await session.rollback()
            raise


@asynccontextmanager
async def worker_db_session() -> AsyncIterator[AsyncSession]:
    """Standalone session context manager for ARQ background workers."""
    async with AsyncSessionFactory() as session:
        try:
            yield session
            if session.in_transaction():
                await session.commit()
        except Exception:
            if session.in_transaction():
                await session.rollback()
            raise


async def check_database_ready() -> bool:
    """Verify PostgreSQL connectivity for readiness probes."""
    async with AsyncSessionFactory() as session:
        result = await session.execute(text("SELECT 1"))
        return bool(result.scalar_one() == 1)
