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


class SimulationScenario(Base):
    __tablename__ = "simulation_scenarios"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    base_period_start: Mapped[date] = mapped_column(Date, nullable=False)
    base_period_end: Mapped[date] = mapped_column(Date, nullable=False)
    cost_metric: Mapped[str] = mapped_column(String(16), nullable=False, default="effective")
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False, default="USD")
    parameters: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    baseline_monthly_billed: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    baseline_monthly_effective: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    projected_monthly_billed: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    projected_monthly_effective: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    estimated_monthly_savings: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    estimated_annual_savings: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    reduction_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    breakdown: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    assumptions_disclosure: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    operational_tradeoffs: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    reproducibility_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SavingsLedgerEntry(Base):
    __tablename__ = "savings_ledger"
    __table_args__ = (UniqueConstraint("recommendation_id", name="uq_savings_ledger_rec"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("optimization_recommendations.id", ondelete="CASCADE"),
        nullable=True,
    )
    scenario_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("simulation_scenarios.id", ondelete="SET NULL"),
        nullable=True,
    )
    record_stage: Mapped[str] = mapped_column(String(24), nullable=False, default="identified")
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    provider_key: Mapped[str] = mapped_column(String(32), nullable=False)
    service_name: Mapped[str] = mapped_column(String(160), nullable=False)
    sub_account_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    resource_id: Mapped[str | None] = mapped_column(String(512), nullable=True)
    target_scope_filter: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False, default="USD")
    baseline_window_start: Mapped[date] = mapped_column(Date, nullable=False)
    baseline_window_end: Mapped[date] = mapped_column(Date, nullable=False)
    baseline_daily_effective: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    baseline_monthly_effective: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    expected_monthly_savings: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    simulated_monthly_savings: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal("0")
    )
    verification_window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    verification_start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    verification_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    realized_savings_to_date: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal("0")
    )
    observed_monthly_runrate_savings: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal("0")
    )
    realization_rate_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    evidence_source: Mapped[str] = mapped_column(String(32), nullable=False)
    attribution_methodology: Mapped[str] = mapped_column(Text, nullable=False)
    confounding_flags: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    daily_verification_series: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    overlap_group_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    is_double_count_protected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    implemented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_evaluated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
