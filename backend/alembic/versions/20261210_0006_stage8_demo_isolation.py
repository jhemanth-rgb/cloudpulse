"""Stage 8 isolated demo workspaces schema and SECURITY DEFINER lookup helpers.

Revision ID: 20261210_0006
Revises: 20261210_0005
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261210_0006"
down_revision: str | None = "20261210_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "organizations",
        sa.Column("demo_profile_key", sa.String(48), nullable=True),
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_orgs_demo_profile_key
        ON organizations (demo_profile_key)
        WHERE demo_profile_key IS NOT NULL;
        """
    )

    op.add_column(
        "users",
        sa.Column("is_demo_user", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION demo_list_workspaces()
        RETURNS TABLE (
            organization_id UUID,
            organization_name VARCHAR(160),
            organization_slug VARCHAR(100),
            reporting_currency CHAR(3),
            scale_tier VARCHAR(32),
            demo_profile_key VARCHAR(48)
        )
        LANGUAGE SQL
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT
                o.id AS organization_id,
                o.name AS organization_name,
                o.slug AS organization_slug,
                o.reporting_currency,
                o.scale_tier,
                o.demo_profile_key
            FROM organizations o
            WHERE o.is_demo = true
              AND o.demo_profile_key IS NOT NULL
            ORDER BY
                CASE o.demo_profile_key
                    WHEN 'startup-aws' THEN 1
                    WHEN 'enterprise-multicloud' THEN 2
                    WHEN 'ai-gpu-infra' THEN 3
                    ELSE 99
                END;
        $$;
        """
    )

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cloudpulse_app') THEN
                REVOKE ALL ON FUNCTION demo_list_workspaces() FROM PUBLIC;
                GRANT EXECUTE ON FUNCTION demo_list_workspaces() TO cloudpulse_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS demo_list_workspaces()")
    op.drop_column("users", "is_demo_user")
    op.execute("DROP INDEX IF EXISTS uq_orgs_demo_profile_key")
    op.drop_column("organizations", "demo_profile_key")
    op.drop_column("organizations", "is_demo")
