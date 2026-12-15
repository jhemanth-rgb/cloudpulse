import json
import secrets
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.security import encrypt_credentials_envelope
from app.dependencies.auth import TenantContext
from app.modules.audit import service as audit_service
from app.modules.connections import repository
from app.modules.connections.models import CloudProviderConnection
from app.modules.connections.schemas import CloudAccountOut, ConnectionCreate, ConnectionOut

DEFAULT_CAPABILITIES = {
    "aws": {"read_only": True, "supports_focus": True, "supports_amortized_cost": True},
    "azure": {"read_only": True, "supports_focus": True, "supports_amortized_cost": True},
    "gcp": {"read_only": True, "supports_focus": True, "supports_amortized_cost": True},
    "manual": {"read_only": True, "supports_focus": True, "supports_amortized_cost": True},
}


def _to_out(conn: CloudProviderConnection) -> ConnectionOut:
    return ConnectionOut(
        id=conn.id,
        organization_id=conn.organization_id,
        provider_key=conn.provider_key,
        display_name=conn.display_name,
        auth_mode=conn.auth_mode,
        external_id=conn.external_id,
        config_metadata=conn.config_metadata,
        capabilities=conn.capabilities,
        status=conn.status,
        last_synced_at=conn.last_synced_at,
        last_error_message=conn.last_error_message,
        created_at=conn.created_at,
    )


async def list_connections(session: AsyncSession, tenant: TenantContext) -> list[ConnectionOut]:
    rows = await repository.list_connections(session, tenant.organization_id)
    return [_to_out(r) for r in rows]


async def create_connection(
    session: AsyncSession, tenant: TenantContext, payload: ConnectionCreate
) -> ConnectionOut:
    if payload.auth_mode != "upload_only" and not payload.credentials:
        raise BadRequestError("Credentials payload is required for non-upload connector modes")

    conn_id = uuid.uuid4()
    encrypted_creds: bytes | None = None
    encrypted_dek: bytes | None = None
    if payload.credentials:
        encrypted_creds, encrypted_dek = encrypt_credentials_envelope(
            json.dumps(payload.credentials),
            organization_id=tenant.organization_id,
            connection_id=conn_id,
        )

    external_id = f"cp-{secrets.token_hex(16)}" if payload.auth_mode == "aws_iam_role" else None

    conn = CloudProviderConnection(
        id=conn_id,
        organization_id=tenant.organization_id,
        provider_key=payload.provider_key,
        display_name=payload.display_name.strip(),
        auth_mode=payload.auth_mode,
        encrypted_credentials=encrypted_creds,
        encrypted_dek=encrypted_dek,
        external_id=external_id,
        config_metadata=payload.config_metadata,
        capabilities=DEFAULT_CAPABILITIES.get(payload.provider_key, {"read_only": True}),
        status="healthy" if payload.auth_mode == "upload_only" else "pending",
        created_by=tenant.user.id,
    )
    await repository.create_connection(session, conn)
    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="connector.created",
        resource_type="cloud_provider_connection",
        resource_id=str(conn.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={"provider_key": conn.provider_key, "auth_mode": conn.auth_mode},
    )
    return _to_out(conn)


async def delete_connection(
    session: AsyncSession, tenant: TenantContext, connection_id: uuid.UUID
) -> None:
    conn = await repository.get_connection_by_id(
        session, organization_id=tenant.organization_id, connection_id=connection_id
    )
    if conn is None:
        raise NotFoundError("Cloud connection not found")

    await repository.delete_connection(session, conn)
    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="connector.deleted",
        resource_type="cloud_provider_connection",
        resource_id=str(connection_id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={"provider_key": conn.provider_key},
    )


async def list_cloud_accounts(
    session: AsyncSession, tenant: TenantContext
) -> list[CloudAccountOut]:
    rows = await repository.list_cloud_accounts(session, tenant.organization_id)
    return [
        CloudAccountOut(
            id=r.id,
            provider_key=r.provider_key,
            billing_account_id=r.billing_account_id,
            sub_account_id=r.sub_account_id,
            account_name=r.account_name,
            hierarchy_path=r.hierarchy_path,
            first_seen_at=r.first_seen_at,
            last_seen_at=r.last_seen_at,
        )
        for r in rows
    ]
