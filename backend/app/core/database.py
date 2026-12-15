import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


class Base(DeclarativeBase):
    """SQLAlchemy declarative base for all CLOUDPULSE ORM models."""


def _build_engine() -> AsyncEngine:
    settings = get_settings()
    if settings.environment == "test":
        return create_async_engine(settings.database_url, poolclass=NullPool)
    return create_async_engine(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
    )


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
