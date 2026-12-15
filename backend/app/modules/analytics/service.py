import csv
import io
from datetime import date
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import get_storage_backend
from app.dependencies.auth import TenantContext
from app.modules.analytics import duckdb_service, repository
from app.modules.analytics.schemas import (
    BillingPeriodCostItem,
    BreakdownDimension,
    BreakdownItem,
    CanonicalRecordOut,
    CanonicalRecordsResponse,
    CostBreakdownResponse,
    CostSummaryResponse,
    CostTimeseriesResponse,
    ParquetAnalyticsResponse,
    ProviderCostItem,
    TimeseriesPoint,
)
from app.modules.ingestion.sanitizer import sanitize_csv_cell


async def get_summary(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    start_date: date | None,
    end_date: date | None,
    provider_key: str | None,
    sub_account_id: str | None = None,
    region_id: str | None = None,
    cost_center_id: str | None = None,
    billing_currency: str | None = None,
) -> CostSummaryResponse:
    data = await repository.fetch_summary_totals(
        session,
        organization_id=tenant.organization_id,
        start_date=start_date,
        end_date=end_date,
        provider_key=provider_key,
        sub_account_id=sub_account_id,
        region_id=region_id,
        cost_center_id=cost_center_id,
        billing_currency=billing_currency,
    )
    total_billed: Decimal = data["total_billed"]
    total_effective: Decimal = data["total_effective"]
    total_records: int = data["total_records"]

    provider_items = [
        ProviderCostItem(
            provider_key=str(p["provider_key"]),
            billed_cost=Decimal(p["billed_cost"]),
            effective_cost=Decimal(p["effective_cost"]),
            record_count=int(p["record_count"]),
            share_percent=(
                round(float(Decimal(p["effective_cost"]) / total_effective * 100), 2)
                if total_effective > 0
                else 0.0
            ),
        )
        for p in data["providers"]
    ]

    period_items = [
        BillingPeriodCostItem(
            billing_period_start=p["billing_period_start"],
            billed_cost=Decimal(p["billed_cost"]),
            effective_cost=Decimal(p["effective_cost"]),
            record_count=int(p["record_count"]),
        )
        for p in data["periods"]
    ]

    return CostSummaryResponse(
        has_any_data=total_records > 0,
        period_start=start_date or data["min_date"],
        period_end=end_date or data["max_date"],
        total_billed_cost=total_billed,
        total_effective_cost=total_effective,
        billed_vs_effective_delta=total_billed - total_effective,
        record_count=total_records,
        active_providers=[p.provider_key for p in provider_items],
        provider_totals=provider_items,
        billing_periods=period_items,
    )


async def get_timeseries(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    start_date: date | None,
    end_date: date | None,
    provider_key: str | None,
    sub_account_id: str | None = None,
    region_id: str | None = None,
    cost_center_id: str | None = None,
    billing_currency: str | None = None,
) -> CostTimeseriesResponse:
    rows = await repository.fetch_timeseries(
        session,
        organization_id=tenant.organization_id,
        start_date=start_date,
        end_date=end_date,
        provider_key=provider_key,
        sub_account_id=sub_account_id,
        region_id=region_id,
        cost_center_id=cost_center_id,
        billing_currency=billing_currency,
    )
    points = [
        TimeseriesPoint(
            usage_date=r["usage_date"],
            provider_key=str(r["provider_key"]),
            billed_cost=Decimal(r["billed_cost"]),
            effective_cost=Decimal(r["effective_cost"]),
            record_count=int(r["record_count"]),
        )
        for r in rows
    ]
    return CostTimeseriesResponse(
        period_start=start_date or (points[0].usage_date if points else None),
        period_end=end_date or (points[-1].usage_date if points else None),
        points=points,
    )


async def get_breakdown(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    dimension: BreakdownDimension,
    start_date: date | None,
    end_date: date | None,
    provider_key: str | None,
    sub_account_id: str | None = None,
    region_id: str | None = None,
    cost_center_id: str | None = None,
    billing_currency: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> CostBreakdownResponse:
    rows, total_count, total_billed, total_effective = await repository.fetch_breakdown(
        session,
        organization_id=tenant.organization_id,
        dimension=dimension,
        start_date=start_date,
        end_date=end_date,
        provider_key=provider_key,
        sub_account_id=sub_account_id,
        region_id=region_id,
        cost_center_id=cost_center_id,
        billing_currency=billing_currency,
        limit=limit,
        offset=offset,
    )
    items = [
        BreakdownItem(
            key=str(r["dim_key"]),
            billed_cost=Decimal(r["billed_cost"]),
            effective_cost=Decimal(r["effective_cost"]),
            record_count=int(r["record_count"]),
            share_percent=(
                round(float(Decimal(r["effective_cost"]) / total_effective * 100), 2)
                if total_effective > 0
                else 0.0
            ),
        )
        for r in rows
    ]
    return CostBreakdownResponse(
        dimension=dimension,
        total_billed_cost=total_billed,
        total_effective_cost=total_effective,
        total_count=total_count,
        limit=limit,
        offset=offset,
        items=items,
    )


async def get_canonical_records(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    start_date: date | None,
    end_date: date | None,
    provider_key: str | None,
    service_name: str | None,
    sub_account_id: str | None = None,
    region_id: str | None = None,
    cost_center_id: str | None = None,
    billing_currency: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> CanonicalRecordsResponse:
    rows, total = await repository.fetch_canonical_records(
        session,
        organization_id=tenant.organization_id,
        start_date=start_date,
        end_date=end_date,
        provider_key=provider_key,
        service_name=service_name,
        sub_account_id=sub_account_id,
        region_id=region_id,
        cost_center_id=cost_center_id,
        billing_currency=billing_currency,
        limit=limit,
        offset=offset,
    )
    items = [CanonicalRecordOut(**row) for row in rows]
    return CanonicalRecordsResponse(items=items, total=total, limit=limit, offset=offset)


async def get_parquet_summary(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    provider_key: str | None,
) -> ParquetAnalyticsResponse:
    uris = await repository.list_active_parquet_uris(
        session, tenant.organization_id, provider_key=provider_key
    )
    storage = get_storage_backend()
    return duckdb_service.query_parquet_summary(
        organization_id=tenant.organization_id,
        parquet_keys=uris,
        storage=storage,
    )


async def export_sanitized_csv(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    start_date: date | None,
    end_date: date | None,
    provider_key: str | None,
    service_name: str | None,
    limit: int = 5000,
) -> str:
    rows, _ = await repository.fetch_canonical_records(
        session,
        organization_id=tenant.organization_id,
        start_date=start_date,
        end_date=end_date,
        provider_key=provider_key,
        service_name=service_name,
        limit=limit,
        offset=0,
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "provider_key",
            "billing_period_start",
            "charge_period_start",
            "billing_account_id",
            "sub_account_id",
            "service_category",
            "service_name",
            "charge_category",
            "resource_id",
            "region_id",
            "billing_currency",
            "billed_cost",
            "effective_cost",
            "billed_cost_usd",
            "effective_cost_usd",
            "amortization_status",
            "source_row_ref",
            "original_filename",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                sanitize_csv_cell(r["provider_key"]),
                r["billing_period_start"].isoformat(),
                r["charge_period_start"].isoformat(),
                sanitize_csv_cell(r["billing_account_id"]),
                sanitize_csv_cell(r["sub_account_id"]),
                sanitize_csv_cell(r["service_category"]),
                sanitize_csv_cell(r["service_name"]),
                sanitize_csv_cell(r["charge_category"]),
                sanitize_csv_cell(r["resource_id"]),
                sanitize_csv_cell(r["region_id"]),
                sanitize_csv_cell(r["billing_currency"]),
                str(r["billed_cost"]),
                str(r["effective_cost"]),
                str(r["billed_cost_normalized"]),
                str(r["effective_cost_normalized"]),
                sanitize_csv_cell(r["amortization_status"]),
                sanitize_csv_cell(r["source_row_ref"]),
                sanitize_csv_cell(r["original_filename"]),
            ]
        )
    return output.getvalue()
