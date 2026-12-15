"""Stage 4 billing ingestion: cost centers, raw files, jobs, fx_rates, partitioned canonical & rollups.

Revision ID: 20261210_0002
Revises: 20261210_0001
Create Date: 2026-12-10
"""

from collections.abc import Sequence
from datetime import date

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261210_0002"
down_revision: str | None = "20261210_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _month_ranges(start_year: int, end_year: int) -> list[tuple[str, str, str]]:
    """Generate (suffix, start_iso, end_iso) for monthly partitions."""
    ranges: list[tuple[str, str, str]] = []
    for year in range(start_year, end_year + 1):
        for month in range(1, 13):
            start_d = date(year, month, 1)
            next_d = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
            ranges.append((f"{year}_{month:02d}", start_d.isoformat(), next_d.isoformat()))
    return ranges


def upgrade() -> None:
    # 1. Cost Centers & Rules
    op.create_table(
        "cost_centers",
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
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("organization_id", "code", name="uq_cost_center_org_code"),
    )

    op.create_table(
        "cost_center_rules",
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
            "cost_center_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("cost_centers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("match_logic", postgresql.JSONB(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "idx_cc_rules_org_priority",
        "cost_center_rules",
        ["organization_id", "is_active", "priority"],
    )

    # 2. Raw Billing Files & Import Jobs
    op.create_table(
        "raw_billing_files",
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
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("storage_uri", sa.Text(), nullable=False),
        sa.Column("file_format", sa.String(24), nullable=False),
        sa.Column("detected_schema", sa.String(48), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256_checksum", sa.CHAR(64), nullable=False),
        sa.Column(
            "uploaded_by",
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
        sa.CheckConstraint("file_size_bytes > 0", name="ck_raw_file_size_positive"),
        sa.UniqueConstraint("organization_id", "sha256_checksum", name="uq_raw_file_org_sha256"),
    )

    op.create_table(
        "billing_import_jobs",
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
        sa.Column(
            "raw_file_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("raw_billing_files.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("provider_key", sa.String(32), nullable=False),
        sa.Column("billing_period_start", sa.Date(), nullable=False),
        sa.Column("billing_period_end", sa.Date(), nullable=False),
        sa.Column("period_status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("snapshot_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "is_active_snapshot", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("status", sa.String(24), nullable=False, server_default="queued"),
        sa.Column("rows_read", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("rows_inserted", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column(
            "total_billed_cost", sa.Numeric(18, 6), nullable=False, server_default="0"
        ),
        sa.Column(
            "total_effective_cost", sa.Numeric(18, 6), nullable=False, server_default="0"
        ),
        sa.Column(
            "reconciliation_delta", sa.Numeric(18, 6), nullable=False, server_default="0"
        ),
        sa.Column(
            "data_completeness_flags",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("canonical_parquet_uri", sa.Text(), nullable=True),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "idx_import_jobs_active",
        "billing_import_jobs",
        ["organization_id", "provider_key", "billing_period_start", "is_active_snapshot"],
    )

    # 3. FX Rates (Global Reference Table)
    op.create_table(
        "fx_rates",
        sa.Column("rate_date", sa.Date(), nullable=False),
        sa.Column("base_currency", sa.CHAR(3), nullable=False),
        sa.Column("quote_currency", sa.CHAR(3), nullable=False),
        sa.Column("rate", sa.Numeric(18, 8), nullable=False),
        sa.Column("source", sa.String(64), nullable=False, server_default="reference_seed"),
        sa.CheckConstraint("rate > 0", name="ck_fx_rate_positive"),
        sa.PrimaryKeyConstraint("rate_date", "base_currency", "quote_currency"),
    )

    # Seed baseline FX rates for deterministic multi-currency normalization
    op.execute(
        """
        INSERT INTO fx_rates (rate_date, base_currency, quote_currency, rate, source) VALUES
        ('2024-01-01', 'USD', 'USD', 1.00000000, 'identity'),
        ('2024-01-01', 'EUR', 'USD', 1.09000000, 'reference_seed'),
        ('2024-01-01', 'USD', 'EUR', 0.91743119, 'reference_seed'),
        ('2024-01-01', 'GBP', 'USD', 1.27000000, 'reference_seed'),
        ('2024-01-01', 'USD', 'GBP', 0.78740157, 'reference_seed'),
        ('2024-01-01', 'EUR', 'GBP', 0.85826772, 'reference_seed'),
        ('2024-01-01', 'GBP', 'EUR', 1.16513761, 'reference_seed'),
        ('2024-01-01', 'CAD', 'USD', 0.74000000, 'reference_seed'),
        ('2024-01-01', 'AUD', 'USD', 0.66000000, 'reference_seed'),
        ('2024-01-01', 'INR', 'USD', 0.01200000, 'reference_seed');
        """
    )

    # 4. Canonical Cost Records (Monthly Range Partitioned on charge_period_start)
    op.execute(
        """
        CREATE TABLE canonical_cost_records (
            organization_id             UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            id                          UUID NOT NULL DEFAULT gen_random_uuid(),
            import_job_id               UUID NOT NULL REFERENCES billing_import_jobs(id) ON DELETE CASCADE,
            raw_file_id                 UUID REFERENCES raw_billing_files(id) ON DELETE SET NULL,
            source_row_ref              VARCHAR(128) NOT NULL,
            idempotency_hash            CHAR(64) NOT NULL,
            schema_version              VARCHAR(24) NOT NULL DEFAULT 'cp_v1_focus_1_2',

            billing_period_start        TIMESTAMPTZ NOT NULL,
            billing_period_end          TIMESTAMPTZ NOT NULL,
            charge_period_start         TIMESTAMPTZ NOT NULL,
            charge_period_end           TIMESTAMPTZ NOT NULL,

            provider_key                VARCHAR(32) NOT NULL,
            service_provider_name       VARCHAR(128),
            publisher_name              VARCHAR(128),
            billing_account_id          VARCHAR(160) NOT NULL,
            billing_account_name        VARCHAR(200),
            sub_account_id              VARCHAR(160),
            sub_account_name            VARCHAR(200),

            service_category            VARCHAR(64) NOT NULL,
            service_name                VARCHAR(160) NOT NULL,
            charge_category             VARCHAR(32) NOT NULL,
            charge_description          TEXT,
            sku_id                      VARCHAR(200),
            usage_quantity              NUMERIC(24, 8),
            usage_unit                  VARCHAR(64),
            region_id                   VARCHAR(80),
            region_name                 VARCHAR(120),
            resource_id                 VARCHAR(512),
            resource_name               VARCHAR(255),
            resource_type               VARCHAR(128),
            cost_center_id              UUID REFERENCES cost_centers(id) ON DELETE SET NULL,

            billing_currency            CHAR(3) NOT NULL,
            billed_cost                 NUMERIC(18, 6) NOT NULL,
            effective_cost              NUMERIC(18, 6) NOT NULL,
            list_cost                   NUMERIC(18, 6),
            contracted_cost             NUMERIC(18, 6),
            normalized_currency         CHAR(3) NOT NULL DEFAULT 'USD',
            fx_rate_applied             NUMERIC(18, 8) NOT NULL DEFAULT 1.0,
            billed_cost_normalized      NUMERIC(18, 6) NOT NULL,
            effective_cost_normalized   NUMERIC(18, 6) NOT NULL,
            amortization_status         VARCHAR(40) NOT NULL,

            tags                        JSONB NOT NULL DEFAULT '{}'::jsonb,
            provider_extensions         JSONB NOT NULL DEFAULT '{}'::jsonb,
            is_active_snapshot          BOOLEAN NOT NULL DEFAULT true,
            created_at                  TIMESTAMPTZ NOT NULL DEFAULT now(),

            PRIMARY KEY (organization_id, charge_period_start, id)
        ) PARTITION BY RANGE (charge_period_start);
        """
    )

    op.execute(
        "CREATE INDEX idx_canonical_org_active_time ON canonical_cost_records "
        "(organization_id, is_active_snapshot, charge_period_start)"
    )
    op.execute(
        "CREATE INDEX idx_canonical_org_service ON canonical_cost_records "
        "(organization_id, provider_key, service_category, service_name)"
    )
    op.execute(
        "CREATE INDEX idx_canonical_org_resource ON canonical_cost_records "
        "(organization_id, resource_id) WHERE resource_id IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX idx_canonical_tags_gin ON canonical_cost_records "
        "USING GIN (tags jsonb_path_ops)"
    )
    op.execute(
        "CREATE INDEX idx_canonical_job_id ON canonical_cost_records "
        "(organization_id, import_job_id)"
    )

    # 5. Daily Rollups (Monthly Range Partitioned on usage_date)
    op.execute(
        """
        CREATE TABLE cost_daily_rollups (
            organization_id             UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            usage_date                  DATE NOT NULL,
            provider_key                VARCHAR(32) NOT NULL,
            sub_account_id              VARCHAR(160) NOT NULL DEFAULT '',
            service_category            VARCHAR(64) NOT NULL,
            service_name                VARCHAR(160) NOT NULL,
            charge_category             VARCHAR(32) NOT NULL,
            region_id                   VARCHAR(80) NOT NULL DEFAULT 'global',
            cost_center_id              UUID REFERENCES cost_centers(id) ON DELETE SET NULL,
            billing_currency            CHAR(3) NOT NULL,
            normalized_currency         CHAR(3) NOT NULL DEFAULT 'USD',
            billed_cost_normalized      NUMERIC(18, 6) NOT NULL,
            effective_cost_normalized   NUMERIC(18, 6) NOT NULL,
            usage_quantity_sum          NUMERIC(24, 8),
            record_count                BIGINT NOT NULL,
            import_job_id               UUID NOT NULL REFERENCES billing_import_jobs(id) ON DELETE CASCADE,
            PRIMARY KEY (
                organization_id, usage_date, provider_key, sub_account_id,
                service_name, charge_category, region_id, billing_currency
            )
        ) PARTITION BY RANGE (usage_date);
        """
    )

    op.execute(
        "CREATE INDEX idx_rollups_org_date ON cost_daily_rollups (organization_id, usage_date DESC)"
    )
    op.execute(
        "CREATE INDEX idx_rollups_org_cc ON cost_daily_rollups "
        "(organization_id, cost_center_id, usage_date DESC)"
    )

    # Provision monthly partitions (2024-01 through 2027-12) + default catch-all partitions
    for suffix, start_iso, end_iso in _month_ranges(2024, 2027):
        op.execute(
            f"""
            CREATE TABLE canonical_cost_records_{suffix}
            PARTITION OF canonical_cost_records
            FOR VALUES FROM ('{start_iso} 00:00:00+00') TO ('{end_iso} 00:00:00+00');
            """
        )
        op.execute(
            f"""
            CREATE TABLE cost_daily_rollups_{suffix}
            PARTITION OF cost_daily_rollups
            FOR VALUES FROM ('{start_iso}') TO ('{end_iso}');
            """
        )

    op.execute(
        "CREATE TABLE canonical_cost_records_default PARTITION OF canonical_cost_records DEFAULT;"
    )
    op.execute(
        "CREATE TABLE cost_daily_rollups_default PARTITION OF cost_daily_rollups DEFAULT;"
    )

    # 6. Enable & Force Row-Level Security on all tenant-scoped tables
    for tbl in (
        "cost_centers",
        "cost_center_rules",
        "raw_billing_files",
        "billing_import_jobs",
        "canonical_cost_records",
        "cost_daily_rollups",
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

    # 7. Grant runtime permissions to cloudpulse_app
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cloudpulse_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO cloudpulse_app;
                REVOKE UPDATE, DELETE ON audit_logs FROM cloudpulse_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for tbl in (
        "cost_daily_rollups",
        "canonical_cost_records",
        "billing_import_jobs",
        "raw_billing_files",
        "cost_center_rules",
        "cost_centers",
    ):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{tbl} ON {tbl}")
        op.execute(f"ALTER TABLE {tbl} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY")

    op.execute("DROP TABLE IF EXISTS cost_daily_rollups CASCADE")
    op.execute("DROP TABLE IF EXISTS canonical_cost_records CASCADE")
    op.drop_table("fx_rates")
    op.drop_index("idx_import_jobs_active", table_name="billing_import_jobs")
    op.drop_table("billing_import_jobs")
    op.drop_table("raw_billing_files")
    op.drop_index("idx_cc_rules_org_priority", table_name="cost_center_rules")
    op.drop_table("cost_center_rules")
    op.drop_table("cost_centers")
