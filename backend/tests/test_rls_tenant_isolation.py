import uuid

import pytest
from cryptography.exceptions import InvalidTag
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.security import decrypt_credentials_envelope, encrypt_credentials_envelope


def _email(tag: str) -> str:
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


@pytest.mark.asyncio
async def test_cross_tenant_rls_and_api_isolation(client: AsyncClient) -> None:
    pw = "IsolationPass#2026"

    org_a_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": _email("tenant-a"),
            "password": pw,
            "full_name": "Tenant A Owner",
            "organization_name": "Tenant A Corp",
        },
    )
    org_b_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": _email("tenant-b"),
            "password": pw,
            "full_name": "Tenant B Owner",
            "organization_name": "Tenant B Corp",
        },
    )
    assert org_a_reg.status_code == 201
    assert org_b_reg.status_code == 201

    token_a = org_a_reg.json()["access_token"]
    org_a_id = org_a_reg.json()["active_organization_id"]
    token_b = org_b_reg.json()["access_token"]
    org_b_id = org_b_reg.json()["active_organization_id"]

    # Create a connection inside Tenant B
    conn_b = await client.post(
        "/api/v1/connections",
        headers={"Authorization": f"Bearer {token_b}", "X-Organization-Id": org_b_id},
        json={
            "provider_key": "gcp",
            "display_name": "Tenant B BigQuery",
            "auth_mode": "gcp_sa",
            "credentials": {"project_id": "secret-tenant-b"},
            "config_metadata": {"dataset": "billing_focus"},
        },
    )
    assert conn_b.status_code == 201
    conn_b_id = conn_b.json()["id"]

    # 1. API isolation: Tenant A cannot query Tenant B via header or delete Tenant B connection
    assert (
        await client.get(
            "/api/v1/connections",
            headers={"Authorization": f"Bearer {token_a}", "X-Organization-Id": org_b_id},
        )
    ).status_code == 403

    assert (
        await client.delete(
            f"/api/v1/connections/{conn_b_id}",
            headers={"Authorization": f"Bearer {token_a}", "X-Organization-Id": org_a_id},
        )
    ).status_code == 404

    # 2. Direct SQL RLS verification using runtime non-superuser role `cloudpulse_app`
    settings = get_settings()
    app_engine = create_async_engine(settings.database_url)
    try:
        async with app_engine.begin() as conn:
            # Unset tenant context must return 0 rows on all tenant-scoped tables
            no_ctx_count = (
                await conn.execute(text("SELECT COUNT(*) FROM cloud_provider_connections"))
            ).scalar_one()
            assert no_ctx_count == 0

            # Binding context to Org A must still return 0 rows for Org B's connection
            await conn.execute(
                text("SELECT set_config('app.current_tenant_id', :tid, true)"),
                {"tid": org_a_id},
            )
            cross_read = (
                await conn.execute(
                    text("SELECT id FROM cloud_provider_connections WHERE id = :cid"),
                    {"cid": conn_b_id},
                )
            ).all()
            assert cross_read == []

            cross_org_read = (
                await conn.execute(
                    text("SELECT id FROM organizations WHERE id = :oid"),
                    {"oid": org_b_id},
                )
            ).all()
            assert cross_org_read == []

            # Attempting to INSERT into Org B while context is Org A must trigger RLS error
            with pytest.raises(DBAPIError):
                await conn.execute(
                    text(
                        """
                        INSERT INTO cloud_accounts (
                            organization_id, provider_key, billing_account_id
                        )
                        VALUES (:oid, 'aws', '999999999999')
                        """
                    ),
                    {"oid": org_b_id},
                )

        # 3. Audit log immutability check: cloudpulse_app cannot UPDATE or DELETE audit_logs
        async with app_engine.begin() as conn:
            await conn.execute(
                text("SELECT set_config('app.current_tenant_id', :tid, true)"),
                {"tid": org_a_id},
            )
            with pytest.raises(DBAPIError):
                await conn.execute(text("DELETE FROM audit_logs"))
    finally:
        await app_engine.dispose()


def test_envelope_encryption_aad_blocks_cross_tenant_transplant() -> None:
    org_a = uuid.uuid4()
    org_b = uuid.uuid4()
    conn_id = uuid.uuid4()

    enc_creds, enc_dek = encrypt_credentials_envelope(
        '{"secret": "tenant-a-only"}',
        organization_id=org_a,
        connection_id=conn_id,
    )
    assert (
        decrypt_credentials_envelope(
            enc_creds, enc_dek, organization_id=org_a, connection_id=conn_id
        )
        == '{"secret": "tenant-a-only"}'
    )
    with pytest.raises(InvalidTag):
        decrypt_credentials_envelope(
            enc_creds, enc_dek, organization_id=org_b, connection_id=conn_id
        )
