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


class CostAnomaly(Base):
    __tablename__ = "anomalies"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "detected_date",
            "scope_type",
            "scope_ref",
            "cost_metric",
            name="uq_anomalies_org_date_scope_metric",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    detected_date: Mapped[date] = mapped_column(Date, nullable=False)
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scope_ref: Mapped[str] = mapped_column(String(160), nullable=False)
    provider_key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    service_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    cost_metric: Mapped[str] = mapped_column(String(16), nullable=False, default="effective")
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False, default="USD")
    actual_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    expected_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    expected_upper_bound: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    deviation_amount: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    deviation_pct: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    mad_score: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    confidence_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False, default=Decimal("0.5000")
    )
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    detection_mode: Mapped[str] = mapped_column(
        String(32), nullable=False, default="non_seasonal_mad"
    )
    is_observed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    history_days_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    top_contributors: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    evidence_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class OptimizationRecommendation(Base):
    __tablename__ = "optimization_recommendations"
    __table_args__ = (UniqueConstraint("organization_id", "dedupe_key", name="uq_recs_org_dedupe"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    dedupe_key: Mapped[str] = mapped_column(String(128), nullable=False)
    provider_key: Mapped[str] = mapped_column(String(32), nullable=False)
    sub_account_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    resource_id: Mapped[str | None] = mapped_column(String(512), nullable=True)
    service_category: Mapped[str] = mapped_column(String(64), nullable=False, default="Other")
    service_name: Mapped[str] = mapped_column(String(160), nullable=False)
    recommendation_type: Mapped[str] = mapped_column(String(64), nullable=False)
    optimization_category: Mapped[str] = mapped_column(
        String(64), nullable=False, default="waste_detection"
    )
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_tier: Mapped[str] = mapped_column(String(24), nullable=False)
    confidence_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False, default=Decimal("0.5000")
    )
    evidence_source: Mapped[str] = mapped_column(String(32), nullable=False)
    impact_calculable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    estimated_monthly_savings: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal("0")
    )
    estimated_annual_savings: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal("0")
    )
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False, default="USD")
    evidence_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    calculation_methodology: Mapped[str] = mapped_column(Text, nullable=False, default="")
    assumptions: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    implementation_complexity: Mapped[str] = mapped_column(
        String(16), nullable=False, default="medium"
    )
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    operational_impact: Mapped[str] = mapped_column(Text, nullable=False, default="")
    overlap_group_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    data_freshness: Mapped[str] = mapped_column(String(160), nullable=False)
    limitations: Mapped[str] = mapped_column(Text, nullable=False)
    next_investigation: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    implemented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dismissed_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejected_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
