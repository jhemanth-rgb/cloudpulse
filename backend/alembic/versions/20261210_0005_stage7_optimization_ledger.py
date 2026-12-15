"""Stage 7 optimization studio extensions, simulation_scenarios, and savings_ledger with FORCE RLS.

Revision ID: 20261210_0005
Revises: 20261210_0004
Create Date: 2026-12-15
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261210_0005"
down_revision: str | None = "20261210_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Enrich optimization_recommendations while preserving Stage 5 data & constraints
    op.add_column(
        "optimization_recommendations",
        sa.Column("service_category", sa.String(64), nullable=False, server_default="Other"),
    )
    op.add_column(
        "optimization_recommendations",
        sa.Column(
            "optimization_category",
            sa.String(64),
            nullable=False,
            server_default="waste_detection",
        ),
    )
    op.add_column(
        "optimization_recommendations",
        sa.Column(
            "estimated_annual_savings",
            sa.Numeric(18, 6),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "optimization_recommendations",
        sa.Column(
            "confidence_score",
            sa.Numeric(5, 4),
            nullable=False,
            server_default="0.5000",
        ),
    )
    op.add_column(
        "optimization_recommendations",
        sa.Column("calculation_methodology", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "optimization_recommendations",
        sa.Column(
            "assumptions",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "optimization_recommendations",
        sa.Column(
            "implementation_complexity",
            sa.String(16),
            nullable=False,
            server_default="medium",
        ),
    )
    op.add_column(
        "optimization_recommendations",
        sa.Column("risk_level", sa.String(16), nullable=False, server_default="medium"),
    )
    op.add_column(
        "optimization_recommendations",
        sa.Column("operational_impact", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "optimization_recommendations",
        sa.Column("overlap_group_key", sa.String(160), nullable=True),
    )
    op.add_column(
        "optimization_recommendations",
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "optimization_recommendations",
        sa.Column("rejected_reason", sa.Text(), nullable=True),
    )
    op.execute(
        """
        UPDATE optimization_recommendations
        SET estimated_annual_savings = ROUND(estimated_monthly_savings * 12, 6)
        WHERE estimated_annual_savings = 0 AND estimated_monthly_savings > 0
        """
    )
    op.create_check_constraint(
        "ck_recs_estimated_annual_nonneg",
        "optimization_recommendations",
        "estimated_annual_savings >= 0",
    )
    op.create_index(
        "idx_recs_org_category_overlap",
        "optimization_recommendations",
        ["organization_id", "optimization_category", "overlap_group_key"],
    )

    # 2. Create simulation_scenarios table
    op.create_table(
        "simulation_scenarios",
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
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("base_period_start", sa.Date(), nullable=False),
        sa.Column("base_period_end", sa.Date(), nullable=False),
        sa.Column("cost_metric", sa.String(16), nullable=False, server_default="effective"),
        sa.Column("currency", sa.CHAR(3), nullable=False, server_default="USD"),
        sa.Column("parameters", postgresql.JSONB(), nullable=False),
        sa.Column("baseline_monthly_billed", sa.Numeric(18, 6), nullable=False),
        sa.Column("baseline_monthly_effective", sa.Numeric(18, 6), nullable=False),
        sa.Column("projected_monthly_billed", sa.Numeric(18, 6), nullable=False),
        sa.Column("projected_monthly_effective", sa.Numeric(18, 6), nullable=False),
        sa.Column("estimated_monthly_savings", sa.Numeric(18, 6), nullable=False),
        sa.Column("estimated_annual_savings", sa.Numeric(18, 6), nullable=False),
        sa.Column("reduction_pct", sa.Numeric(8, 4), nullable=False),
        sa.Column(
            "breakdown",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "assumptions_disclosure",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "operational_tradeoffs",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("reproducibility_hash", sa.String(64), nullable=False),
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
    )
    op.create_index(
        "idx_sim_scenarios_org_created",
        "simulation_scenarios",
        ["organization_id", "created_at"],
    )

    # 3. Create savings_ledger table
    op.create_table(
        "savings_ledger",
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
            "recommendation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("optimization_recommendations.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "scenario_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("simulation_scenarios.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("record_stage", sa.String(24), nullable=False, server_default="identified"),
        sa.Column("verification_status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("provider_key", sa.String(32), nullable=False),
        sa.Column("service_name", sa.String(160), nullable=False),
        sa.Column("sub_account_id", sa.String(160), nullable=True),
        sa.Column("resource_id", sa.String(512), nullable=True),
        sa.Column(
            "target_scope_filter",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("currency", sa.CHAR(3), nullable=False, server_default="USD"),
        sa.Column("baseline_window_start", sa.Date(), nullable=False),
        sa.Column("baseline_window_end", sa.Date(), nullable=False),
        sa.Column("baseline_daily_effective", sa.Numeric(18, 6), nullable=False),
        sa.Column("baseline_monthly_effective", sa.Numeric(18, 6), nullable=False),
        sa.Column("expected_monthly_savings", sa.Numeric(18, 6), nullable=False),
        sa.Column(
            "simulated_monthly_savings",
            sa.Numeric(18, 6),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "verification_window_days",
            sa.Integer(),
            nullable=False,
            server_default="30",
        ),
        sa.Column("verification_start_date", sa.Date(), nullable=True),
        sa.Column("verification_end_date", sa.Date(), nullable=True),
        sa.Column(
            "realized_savings_to_date",
            sa.Numeric(18, 6),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "observed_monthly_runrate_savings",
            sa.Numeric(18, 6),
            nullable=False,
            server_default="0",
        ),
        sa.Column("realization_rate_pct", sa.Numeric(8, 2), nullable=True),
        sa.Column("evidence_source", sa.String(32), nullable=False),
        sa.Column("attribution_methodology", sa.Text(), nullable=False),
        sa.Column(
            "confounding_flags",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "daily_verification_series",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("overlap_group_key", sa.String(160), nullable=True),
        sa.Column(
            "is_double_count_protected",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("implemented_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_evaluated_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.UniqueConstraint("recommendation_id", name="uq_savings_ledger_rec"),
    )
    op.create_index(
        "idx_savings_ledger_org_stage",
        "savings_ledger",
        ["organization_id", "record_stage", "verification_status"],
    )

    for tbl in ("simulation_scenarios", "savings_ledger"):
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
                GRANT SELECT, INSERT, UPDATE, DELETE
                  ON simulation_scenarios, savings_ledger
                  TO cloudpulse_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for tbl in ("savings_ledger", "simulation_scenarios"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{tbl} ON {tbl}")
        op.execute(f"ALTER TABLE {tbl} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY")

    op.drop_index("idx_savings_ledger_org_stage", table_name="savings_ledger")
    op.drop_table("savings_ledger")
    op.drop_index("idx_sim_scenarios_org_created", table_name="simulation_scenarios")
    op.drop_table("simulation_scenarios")

    op.drop_index("idx_recs_org_category_overlap", table_name="optimization_recommendations")
    op.drop_constraint(
        "ck_recs_estimated_annual_nonneg", "optimization_recommendations", type_="check"
    )
    for col in (
        "rejected_reason",
        "accepted_at",
        "overlap_group_key",
        "operational_impact",
        "risk_level",
        "implementation_complexity",
        "assumptions",
        "calculation_methodology",
        "confidence_score",
        "estimated_annual_savings",
        "optimization_category",
        "service_category",
    ):
        op.drop_column("optimization_recommendations", col)
