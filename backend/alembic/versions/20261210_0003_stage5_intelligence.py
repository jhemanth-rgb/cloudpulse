"""Stage 5 intelligence: anomalies and evidence-backed optimization_recommendations.

Revision ID: 20261210_0003
Revises: 20261210_0002
Create Date: 2026-12-10
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261210_0003"
down_revision: str | None = "20261210_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "anomalies",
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
        sa.Column("detected_date", sa.Date(), nullable=False),
        sa.Column("scope_type", sa.String(32), nullable=False),
        sa.Column("scope_ref", sa.String(160), nullable=False),
        sa.Column("provider_key", sa.String(32), nullable=True),
        sa.Column("service_name", sa.String(160), nullable=True),
        sa.Column("cost_metric", sa.String(16), nullable=False, server_default="effective"),
        sa.Column("currency", sa.CHAR(3), nullable=False, server_default="USD"),
        sa.Column("actual_cost", sa.Numeric(18, 6), nullable=False),
        sa.Column("expected_cost", sa.Numeric(18, 6), nullable=False),
        sa.Column("expected_upper_bound", sa.Numeric(18, 6), nullable=False),
        sa.Column("deviation_amount", sa.Numeric(18, 6), nullable=False),
        sa.Column("deviation_pct", sa.Numeric(10, 4), nullable=False),
        sa.Column("mad_score", sa.Numeric(10, 4), nullable=False),
        sa.Column("confidence_score", sa.Numeric(5, 4), nullable=False, server_default="0.5000"),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column(
            "detection_mode", sa.String(32), nullable=False, server_default="non_seasonal_mad"
        ),
        sa.Column("is_observed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("history_days_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column(
            "top_contributors",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "evidence_payload",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("status", sa.String(24), nullable=False, server_default="open"),
        sa.Column(
            "resolved_by",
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
        sa.UniqueConstraint(
            "organization_id",
            "detected_date",
            "scope_type",
            "scope_ref",
            "cost_metric",
            name="uq_anomalies_org_date_scope_metric",
        ),
    )
    op.create_index(
        "idx_anomalies_org_date", "anomalies", ["organization_id", "detected_date", "status"]
    )

    op.create_table(
        "optimization_recommendations",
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
        sa.Column("dedupe_key", sa.String(128), nullable=False),
        sa.Column("provider_key", sa.String(32), nullable=False),
        sa.Column("sub_account_id", sa.String(160), nullable=True),
        sa.Column("resource_id", sa.String(512), nullable=True),
        sa.Column("service_name", sa.String(160), nullable=False),
        sa.Column("recommendation_type", sa.String(64), nullable=False),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("confidence_tier", sa.String(24), nullable=False),
        sa.Column("evidence_source", sa.String(32), nullable=False),
        sa.Column("impact_calculable", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "estimated_monthly_savings",
            sa.Numeric(18, 6),
            nullable=False,
            server_default="0",
        ),
        sa.Column("currency", sa.CHAR(3), nullable=False, server_default="USD"),
        sa.Column(
            "evidence_payload",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("data_freshness", sa.String(160), nullable=False),
        sa.Column("limitations", sa.Text(), nullable=False),
        sa.Column("next_investigation", sa.Text(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="open"),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column("implemented_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissed_reason", sa.Text(), nullable=True),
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
        sa.CheckConstraint(
            "estimated_monthly_savings >= 0", name="ck_recs_estimated_savings_nonneg"
        ),
        sa.UniqueConstraint("organization_id", "dedupe_key", name="uq_recs_org_dedupe"),
    )
    op.create_index(
        "idx_recs_org_status",
        "optimization_recommendations",
        ["organization_id", "status", "confidence_tier"],
    )

    for tbl in ("anomalies", "optimization_recommendations"):
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation_{tbl} ON {tbl}
              USING (organization_id = app_current_org_id())
              WITH CHECK (organization_id = app_current_org_id());
            """
        )

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cloudpulse_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON anomalies, optimization_recommendations TO cloudpulse_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for tbl in ("optimization_recommendations", "anomalies"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{tbl} ON {tbl}")
        op.execute(f"ALTER TABLE {tbl} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY")

    op.drop_index("idx_recs_org_status", table_name="optimization_recommendations")
    op.drop_table("optimization_recommendations")
    op.drop_index("idx_anomalies_org_date", table_name="anomalies")
    op.drop_table("anomalies")
