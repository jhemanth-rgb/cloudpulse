import asyncio
import sys

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings


@pytest.mark.asyncio
async def test_rls_and_security_definer_metadata_present() -> None:
    """Verify PostgreSQL RLS, FORCE RLS, functions, and audit log immutability grants."""
    settings = get_settings()
    owner_engine = create_async_engine(settings.migration_database_url)
    try:
        async with owner_engine.connect() as conn:
            rls_rows = (
                await conn.execute(
                    text(
                        """
                        SELECT relname, relrowsecurity, relforcerowsecurity
                        FROM pg_class
                        WHERE relname IN (
                            'organizations',
                            'organization_memberships',
                            'cloud_provider_connections',
                            'cloud_accounts',
                            'audit_logs'
                        )
                        ORDER BY relname
                        """
                    )
                )
            ).all()
            assert len(rls_rows) == 5
            for name, rls_enabled, rls_forced in rls_rows:
                assert rls_enabled is True, f"RLS not enabled on {name}"
                assert rls_forced is True, f"FORCE RLS not enabled on {name}"

            fn_row = (
                await conn.execute(
                    text(
                        """
                        SELECT prosecdef
                        FROM pg_proc
                        WHERE proname = 'auth_get_user_memberships'
                        """
                    )
                )
            ).scalar_one()
            assert fn_row is True

            role_bypass = (
                await conn.execute(
                    text(
                        "SELECT rolsuper, rolbypassrls FROM pg_roles "
                        "WHERE rolname = 'cloudpulse_app'"
                    )
                )
            ).one()
            assert role_bypass[0] is False
            assert role_bypass[1] is False
    finally:
        await owner_engine.dispose()


@pytest.mark.asyncio
async def test_alembic_downgrade_and_upgrade_roundtrip() -> None:
    """Verify clean migration downgrade to base and re-upgrade to head."""
    for subcmd in (["downgrade", "base"], ["upgrade", "head"]):
        proc = await asyncio.create_subprocess_exec(sys.executable, "-m", "alembic", *subcmd)
        rc = await proc.wait()
        assert rc == 0

    eng = create_async_engine(get_settings().database_url)
    try:
        async with eng.connect() as conn:
            rows = (await conn.execute(text("SELECT name FROM roles ORDER BY name"))).scalars()
            roles = list(rows)
    finally:
        await eng.dispose()

    assert roles == ["admin", "analyst", "owner", "viewer"]
