"""Stage 3 core foundation: identity, RBAC, organizations, connections, audit logs, and RLS.

Revision ID: 20261210_0001
Revises:
Create Date: 2026-12-10
"""

from collections.abc import Sequence
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261210_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ROLE_DEFS = [
    ("owner", "Organization owner with full administrative and billing control"),
    ("admin", "Administrator managing connectors, members, and governance"),
    ("analyst", "FinOps/Finance/Engineering analyst with triage, upload, and simulation rights"),
    ("viewer", "Read-only observer across authorized dashboards"),
]

PERMISSION_DEFS = [
    ("org:read", "Read organization metadata and settings"),
    ("org:manage", "Update critical organization settings and assign owners"),
    ("analytics:read", "Read cost intelligence, forecasting, and optimization views"),
    ("uploads:create", "Upload billing files and trigger ingestion jobs"),
    ("cost_centers:write", "Create and edit virtual cost centers and rules"),
    ("budgets:write", "Create and edit budgets and alert thresholds"),
    ("waste:triage", "Triage anomalies, recommendations, and savings ledger entries"),
    ("connectors:read", "View configured cloud provider connections"),
    ("connectors:write", "Create, rotate, and delete cloud provider connections"),
    ("connectors:sync", "Trigger manual cloud provider sync"),
    ("members:read", "List organization members and roles"),
    ("members:manage", "Invite members and manage non-owner roles"),
    ("audit:read", "View immutable organization audit logs"),
]

ROLE_PERMISSIONS_MAP = {
    "viewer": {"org:read", "analytics:read"},
    "analyst": {
        "org:read",
        "analytics:read",
        "uploads:create",
        "cost_centers:write",
        "budgets:write",
        "waste:triage",
        "connectors:sync",
    },
    "admin": {
        "org:read",
        "analytics:read",
        "uploads:create",
        "cost_centers:write",
        "budgets:write",
        "waste:triage",
        "connectors:read",
        "connectors:write",
        "connectors:sync",
        "members:read",
        "members:manage",
        "audit:read",
    },
    "owner": {code for code, _ in PERMISSION_DEFS},
}


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')

    # 1. Core tables
    op.create_table(
        "organizations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("slug", sa.String(100), nullable=False, unique=True),
        sa.Column("reporting_currency", sa.CHAR(3), nullable=False, server_default="USD"),
        sa.Column("scale_tier", sa.String(32), nullable=False, server_default="startup"),
        sa.Column("retention_months", sa.Integer(), nullable=False, server_default="24"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("retention_months BETWEEN 3 AND 84", name="ck_org_retention_months"),
    )

    op.create_table(
        "users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "roles",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("name", sa.String(50), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )

    op.create_table(
        "permissions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("code", sa.String(100), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False),
    )

    op.create_table(
        "role_permissions",
        sa.Column(
            "role_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("roles.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "permission_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("permissions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )

    op.create_table(
        "refresh_tokens",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("family_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.create_index("ix_refresh_tokens_family_id", "refresh_tokens", ["family_id"])
    op.create_index("ix_refresh_tokens_token_hash", "refresh_tokens", ["token_hash"], unique=True)

    op.create_table(
        "organization_memberships",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "role_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("roles.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_org_user"),
    )
    op.create_index(
        "idx_org_memberships_user", "organization_memberships", ["user_id", "organization_id"]
    )

    op.create_table(
        "cloud_provider_connections",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider_key", sa.String(32), nullable=False),
        sa.Column("display_name", sa.String(160), nullable=False),
        sa.Column("auth_mode", sa.String(40), nullable=False),
        sa.Column("encrypted_credentials", sa.LargeBinary(), nullable=True),
        sa.Column("encrypted_dek", sa.LargeBinary(), nullable=True),
        sa.Column("external_id", sa.String(128), nullable=True),
        sa.Column(
            "config_metadata",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "capabilities",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "idx_connections_org_provider",
        "cloud_provider_connections",
        ["organization_id", "provider_key"],
    )

    op.create_table(
        "cloud_accounts",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "connection_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("cloud_provider_connections.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("provider_key", sa.String(32), nullable=False),
        sa.Column("billing_account_id", sa.String(160), nullable=False),
        sa.Column("sub_account_id", sa.String(160), nullable=False, server_default=""),
        sa.Column("account_name", sa.String(200), nullable=True),
        sa.Column(
            "hierarchy_path",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "organization_id",
            "provider_key",
            "billing_account_id",
            "sub_account_id",
            name="uq_cloud_account_scope",
        ),
    )
    op.create_index(
        "idx_cloud_accounts_org",
        "cloud_accounts",
        ["organization_id", "provider_key", "sub_account_id"],
    )

    op.create_table(
        "audit_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("resource_type", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(160), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("idx_audit_org_time", "audit_logs", ["organization_id", "created_at"])

    # 2. Seed roles, permissions, role_permissions
    roles_table = sa.table(
        "roles",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("is_system", sa.Boolean),
    )
    perms_table = sa.table(
        "permissions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("description", sa.Text),
    )
    rp_table = sa.table(
        "role_permissions",
        sa.column("role_id", postgresql.UUID(as_uuid=True)),
        sa.column("permission_id", postgresql.UUID(as_uuid=True)),
    )

    role_ids = {name: uuid.uuid4() for name, _ in ROLE_DEFS}
    perm_ids = {code: uuid.uuid4() for code, _ in PERMISSION_DEFS}

    op.bulk_insert(
        roles_table,
        [
            {"id": role_ids[name], "name": name, "description": desc, "is_system": True}
            for name, desc in ROLE_DEFS
        ],
    )
    op.bulk_insert(
        perms_table,
        [
            {"id": perm_ids[code], "code": code, "description": desc}
            for code, desc in PERMISSION_DEFS
        ],
    )
    op.bulk_insert(
        rp_table,
        [
            {"role_id": role_ids[role_name], "permission_id": perm_ids[perm_code]}
            for role_name, perm_codes in ROLE_PERMISSIONS_MAP.items()
            for perm_code in sorted(perm_codes)
        ],
    )

    # 3. Tenant context helper function
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_current_org_id() RETURNS UUID AS $$
          SELECT NULLIF(current_setting('app.current_tenant_id', true), '')::UUID;
        $$ LANGUAGE SQL STABLE;
        """
    )

    # 4. SECURITY DEFINER membership enumeration for login / org selection without BYPASSRLS
    op.execute(
        """
        CREATE OR REPLACE FUNCTION auth_get_user_memberships(p_user_id UUID)
        RETURNS TABLE (
            organization_id UUID,
            organization_name VARCHAR(160),
            organization_slug VARCHAR(100),
            reporting_currency CHAR(3),
            scale_tier VARCHAR(32),
            role_name VARCHAR(50),
            membership_status VARCHAR(24)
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
                r.name AS role_name,
                om.status AS membership_status
            FROM organization_memberships om
            JOIN organizations o ON o.id = om.organization_id
            JOIN roles r ON r.id = om.role_id
            WHERE om.user_id = p_user_id
              AND om.status = 'active'
            ORDER BY om.created_at ASC;
        $$;
        """
    )

    # 5. Row-Level Security & FORCE ROW LEVEL SECURITY on all tenant-scoped tables
    op.execute("ALTER TABLE organizations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organizations FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation_organizations ON organizations
          USING (id = app_current_org_id())
          WITH CHECK (id = app_current_org_id());
        """
    )

    for tbl in (
        "organization_memberships",
        "cloud_provider_connections",
        "cloud_accounts",
        "audit_logs",
    ):
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation_{tbl} ON {tbl}
              USING (organization_id = app_current_org_id())
              WITH CHECK (organization_id = app_current_org_id());
            """
        )

    # 6. Least-privilege runtime role grants (no UPDATE/DELETE on audit_logs)
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cloudpulse_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO cloudpulse_app;
                REVOKE UPDATE, DELETE ON audit_logs FROM cloudpulse_app;
                REVOKE ALL ON FUNCTION auth_get_user_memberships(UUID) FROM PUBLIC;
                GRANT EXECUTE ON FUNCTION auth_get_user_memberships(UUID) TO cloudpulse_app;
                GRANT EXECUTE ON FUNCTION app_current_org_id() TO cloudpulse_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for tbl in (
        "audit_logs",
        "cloud_accounts",
        "cloud_provider_connections",
        "organization_memberships",
    ):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{tbl} ON {tbl}")
        op.execute(f"ALTER TABLE {tbl} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY")

    op.execute("DROP POLICY IF EXISTS tenant_isolation_organizations ON organizations")
    op.execute("ALTER TABLE organizations NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organizations DISABLE ROW LEVEL SECURITY")

    op.execute("DROP FUNCTION IF EXISTS auth_get_user_memberships(UUID)")
    op.execute("DROP FUNCTION IF EXISTS app_current_org_id()")

    op.drop_index("idx_audit_org_time", table_name="audit_logs")
    op.drop_table("audit_logs")

    op.drop_index("idx_cloud_accounts_org", table_name="cloud_accounts")
    op.drop_table("cloud_accounts")

    op.drop_index("idx_connections_org_provider", table_name="cloud_provider_connections")
    op.drop_table("cloud_provider_connections")

    op.drop_index("idx_org_memberships_user", table_name="organization_memberships")
    op.drop_table("organization_memberships")

    op.drop_index("ix_refresh_tokens_token_hash", table_name="refresh_tokens")
    op.drop_index("ix_refresh_tokens_family_id", table_name="refresh_tokens")
    op.drop_index("ix_refresh_tokens_user_id", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")

    op.drop_table("role_permissions")
    op.drop_table("permissions")
    op.drop_table("roles")

    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
    op.drop_table("organizations")
