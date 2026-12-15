import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ForecastRun(Base):
    __tablename__ = "forecasts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scope_ref: Mapped[str] = mapped_column(String(160), nullable=False)
    cost_metric: Mapped[str] = mapped_column(String(16), nullable=False, default="effective")
    granularity: Mapped[str] = mapped_column(String(16), nullable=False, default="daily")
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False, default="USD")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="completed")
    model_name: Mapped[str] = mapped_column(String(64), nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    training_window_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    training_window_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    history_days_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    forecast_horizon_days: Mapped[int] = mapped_column(Integer, nullable=False)
    backtest_mae: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    backtest_wape: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    backtest_bias: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    interval_coverage_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    model_comparison: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    limitations: Mapped[str] = mapped_column(Text, nullable=False)
    data_freshness: Mapped[str] = mapped_column(String(160), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ForecastObservation(Base):
    __tablename__ = "forecast_observations"
    __table_args__ = (UniqueConstraint("forecast_id", "target_date", name="uq_forecast_obs_date"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    forecast_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("forecasts.id", ondelete="CASCADE"), nullable=False
    )
    target_date: Mapped[date] = mapped_column(Date, nullable=False)
    p10_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    p50_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    p90_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)


class Budget(Base):
    __tablename__ = "budgets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scope_ref: Mapped[str] = mapped_column(String(160), nullable=False, default="all")
    period_type: Mapped[str] = mapped_column(String(24), nullable=False, default="monthly")
    cost_metric: Mapped[str] = mapped_column(String(16), nullable=False, default="effective")
    amount_limit: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False, default="USD")
    alert_thresholds: Mapped[list[int]] = mapped_column(
        JSONB, nullable=False, default=lambda: [80, 100]
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class BudgetAlert(Base):
    __tablename__ = "budget_alerts"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "budget_id",
            "period_start",
            "threshold_pct",
            "trigger_type",
            name="uq_budget_alert_period_threshold",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    budget_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("budgets.id", ondelete="CASCADE"), nullable=False
    )
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    threshold_pct: Mapped[int] = mapped_column(Integer, nullable=False)
    trigger_type: Mapped[str] = mapped_column(String(24), nullable=False)
    actual_spend: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    projected_spend: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    utilization_pct: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
