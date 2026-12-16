"""Idempotent runtime database role bootstrap for managed PostgreSQL deployments.

Ensures the least-privilege ``cloudpulse_app`` role (NOSUPERUSER, NOBYPASSRLS)
exists and holds exact table/sequence/function privileges when deploying onto
managed PostgreSQL providers (e.g. Railway) that provision only a single owner role.
"""

from __future__ import annotations

import argparse
import asyncio
import re

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.database import prepare_asyncpg_connection

_SAFE_ROLE_RE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")

_PRE_SQL = text(
    """
DO $$
DECLARE
    v_role text := current_setting('cloudpulse.bs_role', true);
    v_pw   text := current_setting('cloudpulse.bs_pw', true);
    v_can_manage boolean := false;
BEGIN
    IF v_role IS NULL OR v_role = '' THEN
        RETURN;
    END IF;

    SELECT (rolsuper OR rolcreaterole)
    INTO v_can_manage
    FROM pg_roles
    WHERE rolname = current_user;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = v_role) THEN
        IF NOT v_can_manage THEN
            RAISE EXCEPTION 'Runtime role % missing and current user % cannot create roles',
                v_role, current_user;
        END IF;
        EXECUTE format(
            'CREATE ROLE %I LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE '
            'NOINHERIT NOBYPASSRLS',
            v_role,
            v_pw
        );
    ELSIF v_can_manage AND v_pw IS NOT NULL AND v_pw <> '' THEN
        EXECUTE format('ALTER ROLE %I WITH LOGIN PASSWORD %L NOBYPASSRLS', v_role, v_pw);
    END IF;

    EXECUTE format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), v_role);
    EXECUTE format('GRANT USAGE ON SCHEMA public TO %I', v_role);
    EXECUTE format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public '
        'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I',
        current_user,
        v_role
    );
    EXECUTE format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public '
        'GRANT USAGE, SELECT ON SEQUENCES TO %I',
        current_user,
        v_role
    );
    EXECUTE format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public '
        'GRANT EXECUTE ON FUNCTIONS TO %I',
        current_user,
        v_role
    );
END
$$;
"""
)

_POST_SQL = text(
    """
DO $$
DECLARE
    v_role text := current_setting('cloudpulse.bs_role', true);
BEGIN
    IF v_role IS NULL OR v_role = '' THEN
        RETURN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = v_role) THEN
        RETURN;
    END IF;

    EXECUTE format(
        'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO %I',
        v_role
    );
    IF to_regclass('public.audit_logs') IS NOT NULL THEN
        EXECUTE format('REVOKE UPDATE, DELETE ON TABLE public.audit_logs FROM %I', v_role);
    END IF;
    EXECUTE format('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO %I', v_role);
    EXECUTE format('GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO %I', v_role);
END
$$;
"""
)


async def bootstrap_roles(phase: str) -> None:
    settings = get_settings()
    mig_url = make_url(settings.migration_database_url)
    app_url = make_url(settings.database_url)
    app_role = app_url.username or ""
    app_pw = app_url.password or ""

    if not app_role or app_role == mig_url.username:
        return
    if not _SAFE_ROLE_RE.fullmatch(app_role):
        raise ValueError(f"Unsafe runtime database role name: {app_role!r}")

    mig_dsn, connect_args = prepare_asyncpg_connection(settings.migration_database_url)
    engine = create_async_engine(mig_dsn, pool_pre_ping=True, connect_args=connect_args)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text("SELECT set_config('cloudpulse.bs_role', :role, true)"),
                {"role": app_role},
            )
            await conn.execute(
                text("SELECT set_config('cloudpulse.bs_pw', :pw, true)"),
                {"pw": app_pw},
            )
            if phase == "pre":
                await conn.execute(_PRE_SQL)
            elif phase == "post":
                await conn.execute(_POST_SQL)
            else:
                raise ValueError(f"Unsupported phase: {phase}")
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Bootstrap least-privilege runtime DB role")
    parser.add_argument("--phase", choices=["pre", "post"], required=True)
    args = parser.parse_args()
    asyncio.run(bootstrap_roles(args.phase))


if __name__ == "__main__":
    main()
