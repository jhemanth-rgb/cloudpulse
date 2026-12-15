import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    BigInteger,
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


class CostCenter(Base):
    __tablename__ = "cost_centers"
    __table_args__ = (UniqueConstraint("organization_id", "code", name="uq_cost_center_org_code"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CostCenterRule(Base):
    __tablename__ = "cost_center_rules"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    cost_center_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cost_centers.id", ondelete="CASCADE"), nullable=False
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    match_logic: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RawBillingFile(Base):
    __tablename__ = "raw_billing_files"
    __table_args__ = (
        UniqueConstraint("organization_id", "sha256_checksum", name="uq_raw_file_org_sha256"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    connection_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("cloud_provider_connections.id", ondelete="SET NULL"),
        nullable=True,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_uri: Mapped[str] = mapped_column(Text, nullable=False)
    file_format: Mapped[str] = mapped_column(String(24), nullable=False)
    detected_schema: Mapped[str] = mapped_column(String(48), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class BillingImportJob(Base):
    __tablename__ = "billing_import_jobs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    connection_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("cloud_provider_connections.id", ondelete="SET NULL"),
        nullable=True,
    )
    raw_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("raw_billing_files.id", ondelete="SET NULL"), nullable=True
    )
    provider_key: Mapped[str] = mapped_column(String(32), nullable=False)
    billing_period_start: Mapped[date] = mapped_column(Date, nullable=False)
    billing_period_end: Mapped[date] = mapped_column(Date, nullable=False)
    period_status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    snapshot_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active_snapshot: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    rows_read: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    rows_inserted: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    total_billed_cost: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal("0")
    )
    total_effective_cost: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal("0")
    )
    reconciliation_delta: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal("0")
    )
    data_completeness_flags: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    canonical_parquet_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class FxRate(Base):
    __tablename__ = "fx_rates"

    rate_date: Mapped[date] = mapped_column(Date, primary_key=True)
    base_currency: Mapped[str] = mapped_column(CHAR(3), primary_key=True)
    quote_currency: Mapped[str] = mapped_column(CHAR(3), primary_key=True)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="reference_seed")


class CanonicalCostRecord(Base):
    __tablename__ = "canonical_cost_records"

    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    charge_period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    import_job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("billing_import_jobs.id", ondelete="CASCADE"), nullable=False
    )
    raw_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("raw_billing_files.id", ondelete="SET NULL"), nullable=True
    )
    source_row_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    idempotency_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    schema_version: Mapped[str] = mapped_column(
        String(24), nullable=False, default="cp_v1_focus_1_2"
    )
    billing_period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    billing_period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    charge_period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    provider_key: Mapped[str] = mapped_column(String(32), nullable=False)
    service_provider_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    publisher_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    billing_account_id: Mapped[str] = mapped_column(String(160), nullable=False)
    billing_account_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    sub_account_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    sub_account_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    service_category: Mapped[str] = mapped_column(String(64), nullable=False)
    service_name: Mapped[str] = mapped_column(String(160), nullable=False)
    charge_category: Mapped[str] = mapped_column(String(32), nullable=False)
    charge_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    sku_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    usage_quantity: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    usage_unit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    region_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    region_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    resource_id: Mapped[str | None] = mapped_column(String(512), nullable=True)
    resource_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    resource_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    cost_center_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    billing_currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    billed_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    effective_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    list_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    contracted_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    normalized_currency: Mapped[str] = mapped_column(CHAR(3), nullable=False, default="USD")
    fx_rate_applied: Mapped[Decimal] = mapped_column(
        Numeric(18, 8), nullable=False, default=Decimal("1.0")
    )
    billed_cost_normalized: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    effective_cost_normalized: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    amortization_status: Mapped[str] = mapped_column(String(40), nullable=False)
    tags: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    provider_extensions: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_active_snapshot: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CostDailyRollup(Base):
    __tablename__ = "cost_daily_rollups"

    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    usage_date: Mapped[date] = mapped_column(Date, primary_key=True)
    provider_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    sub_account_id: Mapped[str] = mapped_column(String(160), primary_key=True, default="")
    service_name: Mapped[str] = mapped_column(String(160), primary_key=True)
    charge_category: Mapped[str] = mapped_column(String(32), primary_key=True)
    region_id: Mapped[str] = mapped_column(String(80), primary_key=True, default="global")
    billing_currency: Mapped[str] = mapped_column(CHAR(3), primary_key=True)
    service_category: Mapped[str] = mapped_column(String(64), nullable=False)
    cost_center_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    normalized_currency: Mapped[str] = mapped_column(CHAR(3), nullable=False, default="USD")
    billed_cost_normalized: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    effective_cost_normalized: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    usage_quantity_sum: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    record_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    import_job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
