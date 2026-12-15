import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.dependencies.auth import TenantContext, require_permission
from app.modules.connections import service
from app.modules.connections.schemas import CloudAccountOut, ConnectionCreate, ConnectionOut

router = APIRouter(prefix="/connections", tags=["Cloud Connections"])


@router.get("", response_model=list[ConnectionOut])
async def list_connections(
    tenant: TenantContext = Depends(require_permission("connectors:read")),
    session: AsyncSession = Depends(get_db_session),
) -> list[ConnectionOut]:
    return await service.list_connections(session, tenant)


@router.post("", response_model=ConnectionOut, status_code=status.HTTP_201_CREATED)
async def create_connection(
    payload: ConnectionCreate,
    tenant: TenantContext = Depends(require_permission("connectors:write")),
    session: AsyncSession = Depends(get_db_session),
) -> ConnectionOut:
    return await service.create_connection(session, tenant, payload)


@router.delete("/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_connection(
    connection_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission("connectors:write")),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    await service.delete_connection(session, tenant, connection_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/accounts", response_model=list[CloudAccountOut])
async def list_cloud_accounts(
    tenant: TenantContext = Depends(require_permission("org:read")),
    session: AsyncSession = Depends(get_db_session),
) -> list[CloudAccountOut]:
    return await service.list_cloud_accounts(session, tenant)
