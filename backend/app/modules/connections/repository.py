import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.connections.models import CloudAccount, CloudProviderConnection


async def list_connections(
    session: AsyncSession, organization_id: uuid.UUID
) -> list[CloudProviderConnection]:
    stmt = (
        select(CloudProviderConnection)
        .where(CloudProviderConnection.organization_id == organization_id)
        .order_by(CloudProviderConnection.created_at.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_connection_by_id(
    session: AsyncSession, *, organization_id: uuid.UUID, connection_id: uuid.UUID
) -> CloudProviderConnection | None:
    stmt = select(CloudProviderConnection).where(
        CloudProviderConnection.organization_id == organization_id,
        CloudProviderConnection.id == connection_id,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def create_connection(
    session: AsyncSession, conn: CloudProviderConnection
) -> CloudProviderConnection:
    session.add(conn)
    await session.flush()
    return conn


async def delete_connection(session: AsyncSession, conn: CloudProviderConnection) -> None:
    await session.delete(conn)
    await session.flush()


async def list_cloud_accounts(
    session: AsyncSession, organization_id: uuid.UUID
) -> list[CloudAccount]:
    stmt = (
        select(CloudAccount)
        .where(CloudAccount.organization_id == organization_id)
        .order_by(CloudAccount.provider_key, CloudAccount.billing_account_id)
    )
    return list((await session.execute(stmt)).scalars().all())
