"""Stage 6 forecasting & budget intelligence tables with FORCE ROW LEVEL SECURITY.

Revision ID: 20261210_0004
Revises: 20261210_0003
Create Date: 2026-12-10
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261210_0004"
down_revision: str | None = "20261210_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "forecasts",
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
        sa.Column("scope_type", sa.String(32), nullable=False),
        sa.Column("scope_ref", sa.String(160), nullable=False),
        sa.Column("cost_metric", sa.String(16), nullable=False, server_default="effective"),
        sa.Column("granularity", sa.String(16), nullable=False, server_default="daily"),
        sa.Column("currency", sa.CHAR(3), nullable=False, server_default="USD"),
        sa.Column("status", sa.String(24), nullable=False, server_default="completed"),
        sa.Column("model_name", sa.String(64), nullable=False),
        sa.Column("model_version", sa.String(64), nullable=False),
        sa.Column("training_window_start", sa.Date(), nullable=True),
        sa.Column("training_window_end", sa.Date(), nullable=True),
        sa.Column("history_days_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("forecast_horizon_days", sa.Integer(), nullable=False),
        sa.Column("backtest_mae", sa.Numeric(18, 6), nullable=True),
        sa.Column("backtest_wape", sa.Numeric(10, 4), nullable=True),
        sa.Column("backtest_bias", sa.Numeric(18, 6), nullable=True),
        sa.Column("interval_coverage_pct", sa.Numeric(8, 4), nullable=True),
        sa.Column(
            "model_comparison",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("limitations", sa.Text(), nullable=False),
        sa.Column("data_freshness", sa.String(160), nullable=False),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "idx_forecasts_org_scope",
        "forecasts",
        ["organization_id", "scope_type", "scope_ref", "generated_at"],
    )

    op.create_table(
        "forecast_observations",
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
            "forecast_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("forecasts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("target_date", sa.Date(), nullable=False),
        sa.Column("p10_cost", sa.Numeric(18, 6), nullable=False),
        sa.Column("p50_cost", sa.Numeric(18, 6), nullable=False),
        sa.Column("p90_cost", sa.Numeric(18, 6), nullable=False),
        sa.UniqueConstraint("forecast_id", "target_date", name="uq_forecast_obs_date"),
    )
    op.create_index(
        "idx_forecast_obs_forecast", "forecast_observations", ["forecast_id", "target_date"]
    )

    op.create_table(
        "budgets",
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
        sa.Column("scope_type", sa.String(32), nullable=False),
        sa.Column("scope_ref", sa.String(160), nullable=False, server_default="all"),
        sa.Column("period_type", sa.String(24), nullable=False, server_default="monthly"),
        sa.Column("cost_metric", sa.String(16), nullable=False, server_default="effective"),
        sa.Column("amount_limit", sa.Numeric(18, 6), nullable=False),
        sa.Column("currency", sa.CHAR(3), nullable=False, server_default="USD"),
        sa.Column(
            "alert_thresholds",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[80, 100]'::jsonb"),
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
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
        sa.CheckConstraint("amount_limit > 0", name="ck_budget_amount_positive"),
    )
    op.create_index("idx_budgets_org_active", "budgets", ["organization_id", "is_active"])

    op.create_table(
        "budget_alerts",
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
            "budget_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("budgets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("threshold_pct", sa.Integer(), nullable=False),
        sa.Column("trigger_type", sa.String(24), nullable=False),
        sa.Column("actual_spend", sa.Numeric(18, 6), nullable=False),
        sa.Column("projected_spend", sa.Numeric(18, 6), nullable=False),
        sa.Column("utilization_pct", sa.Numeric(10, 4), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="open"),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "organization_id",
            "budget_id",
            "period_start",
            "threshold_pct",
            "trigger_type",
            name="uq_budget_alert_period_threshold",
        ),
    )

    for tbl in ("forecasts", "forecast_observations", "budgets", "budget_alerts"):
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
                  ON forecasts, forecast_observations, budgets, budget_alerts
                  TO cloudpulse_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for tbl in ("budget_alerts", "budgets", "forecast_observations", "forecasts"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{tbl} ON {tbl}")
        op.execute(f"ALTER TABLE {tbl} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY")

    op.drop_table("budget_alerts")
    op.drop_index("idx_budgets_org_active", table_name="budgets")
    op.drop_table("budgets")
    op.drop_index("idx_forecast_obs_forecast", table_name="forecast_observations")
    op.drop_table("forecast_observations")
    op.drop_index("idx_forecasts_org_scope", table_name="forecasts")
    op.drop_table("forecasts")
