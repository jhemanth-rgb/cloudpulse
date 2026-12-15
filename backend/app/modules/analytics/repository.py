import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, String, bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analytics.schemas import BreakdownDimension

_SUMMARY_SQL = text(
    """
    SELECT
        MIN(usage_date) AS min_date,
        MAX(usage_date) AS max_date,
        COALESCE(SUM(billed_cost_normalized), 0) AS total_billed,
        COALESCE(SUM(effective_cost_normalized), 0) AS total_effective,
        COALESCE(SUM(record_count), 0) AS total_records
    FROM cost_daily_rollups
    WHERE organization_id = :org_id
      AND (:start_date IS NULL OR usage_date >= :start_date)
      AND (:end_date IS NULL OR usage_date <= :end_date)
      AND (:provider_key IS NULL OR provider_key = :provider_key)
      AND (:sub_account_id IS NULL OR sub_account_id = :sub_account_id)
      AND (:region_id IS NULL OR region_id = :region_id)
      AND (:cost_center_id IS NULL OR CAST(cost_center_id AS TEXT) = :cost_center_id)
      AND (:billing_currency IS NULL OR billing_currency = :billing_currency)
    """
).bindparams(
    bindparam("start_date", type_=Date),
    bindparam("end_date", type_=Date),
    bindparam("provider_key", type_=String),
    bindparam("sub_account_id", type_=String),
    bindparam("region_id", type_=String),
    bindparam("cost_center_id", type_=String),
    bindparam("billing_currency", type_=String),
)

_PROVIDER_TOTALS_SQL = text(
    """
    SELECT
        provider_key,
        COALESCE(SUM(billed_cost_normalized), 0) AS billed_cost,
        COALESCE(SUM(effective_cost_normalized), 0) AS effective_cost,
        COALESCE(SUM(record_count), 0) AS record_count
    FROM cost_daily_rollups
    WHERE organization_id = :org_id
      AND (:start_date IS NULL OR usage_date >= :start_date)
      AND (:end_date IS NULL OR usage_date <= :end_date)
      AND (:provider_key IS NULL OR provider_key = :provider_key)
      AND (:sub_account_id IS NULL OR sub_account_id = :sub_account_id)
      AND (:region_id IS NULL OR region_id = :region_id)
      AND (:cost_center_id IS NULL OR CAST(cost_center_id AS TEXT) = :cost_center_id)
      AND (:billing_currency IS NULL OR billing_currency = :billing_currency)
    GROUP BY provider_key
    ORDER BY effective_cost DESC, provider_key ASC
    """
).bindparams(
    bindparam("start_date", type_=Date),
    bindparam("end_date", type_=Date),
    bindparam("provider_key", type_=String),
    bindparam("sub_account_id", type_=String),
    bindparam("region_id", type_=String),
    bindparam("cost_center_id", type_=String),
    bindparam("billing_currency", type_=String),
)

_BILLING_PERIODS_SQL = text(
    """
    SELECT
        DATE_TRUNC('month', usage_date)::date AS billing_period_start,
        COALESCE(SUM(billed_cost_normalized), 0) AS billed_cost,
        COALESCE(SUM(effective_cost_normalized), 0) AS effective_cost,
        COALESCE(SUM(record_count), 0) AS record_count
    FROM cost_daily_rollups
    WHERE organization_id = :org_id
      AND (:start_date IS NULL OR usage_date >= :start_date)
      AND (:end_date IS NULL OR usage_date <= :end_date)
      AND (:provider_key IS NULL OR provider_key = :provider_key)
      AND (:sub_account_id IS NULL OR sub_account_id = :sub_account_id)
      AND (:region_id IS NULL OR region_id = :region_id)
      AND (:cost_center_id IS NULL OR CAST(cost_center_id AS TEXT) = :cost_center_id)
      AND (:billing_currency IS NULL OR billing_currency = :billing_currency)
    GROUP BY 1
    ORDER BY 1 ASC
    """
).bindparams(
    bindparam("start_date", type_=Date),
    bindparam("end_date", type_=Date),
    bindparam("provider_key", type_=String),
    bindparam("sub_account_id", type_=String),
    bindparam("region_id", type_=String),
    bindparam("cost_center_id", type_=String),
    bindparam("billing_currency", type_=String),
)

_TIMESERIES_SQL = text(
    """
    SELECT
        usage_date,
        provider_key,
        COALESCE(SUM(billed_cost_normalized), 0) AS billed_cost,
        COALESCE(SUM(effective_cost_normalized), 0) AS effective_cost,
        COALESCE(SUM(record_count), 0) AS record_count
    FROM cost_daily_rollups
    WHERE organization_id = :org_id
      AND (:start_date IS NULL OR usage_date >= :start_date)
      AND (:end_date IS NULL OR usage_date <= :end_date)
      AND (:provider_key IS NULL OR provider_key = :provider_key)
      AND (:sub_account_id IS NULL OR sub_account_id = :sub_account_id)
      AND (:region_id IS NULL OR region_id = :region_id)
      AND (:cost_center_id IS NULL OR CAST(cost_center_id AS TEXT) = :cost_center_id)
      AND (:billing_currency IS NULL OR billing_currency = :billing_currency)
    GROUP BY usage_date, provider_key
    ORDER BY usage_date ASC, provider_key ASC
    """
).bindparams(
    bindparam("start_date", type_=Date),
    bindparam("end_date", type_=Date),
    bindparam("provider_key", type_=String),
    bindparam("sub_account_id", type_=String),
    bindparam("region_id", type_=String),
    bindparam("cost_center_id", type_=String),
    bindparam("billing_currency", type_=String),
)

_ROLLUP_BREAKDOWN_SQL = text(
    """
    SELECT
        COALESCE(
            CASE :dimension
                WHEN 'provider_key' THEN r.provider_key
                WHEN 'service_name' THEN r.service_name
                WHEN 'service_category' THEN r.service_category
                WHEN 'sub_account_id' THEN NULLIF(r.sub_account_id, '')
                WHEN 'region_id' THEN r.region_id
                WHEN 'cost_center_id' THEN COALESCE(
                    cc.name || ' (' || cc.code || ')',
                    CAST(r.cost_center_id AS TEXT)
                )
                WHEN 'charge_category' THEN r.charge_category
                WHEN 'billing_period' THEN TO_CHAR(DATE_TRUNC('month', r.usage_date), 'YYYY-MM-01')
                WHEN 'billing_currency' THEN TRIM(r.billing_currency)
                ELSE r.service_name
            END,
            'unassigned'
        ) AS dim_key,
        COALESCE(SUM(r.billed_cost_normalized), 0) AS billed_cost,
        COALESCE(SUM(r.effective_cost_normalized), 0) AS effective_cost,
        COALESCE(SUM(r.record_count), 0) AS record_count
    FROM cost_daily_rollups r
    LEFT JOIN cost_centers cc
      ON cc.id = r.cost_center_id
     AND cc.organization_id = r.organization_id
    WHERE r.organization_id = :org_id
      AND (:start_date IS NULL OR r.usage_date >= :start_date)
      AND (:end_date IS NULL OR r.usage_date <= :end_date)
      AND (:provider_key IS NULL OR r.provider_key = :provider_key)
      AND (:sub_account_id IS NULL OR r.sub_account_id = :sub_account_id)
      AND (:region_id IS NULL OR r.region_id = :region_id)
      AND (:cost_center_id IS NULL OR CAST(r.cost_center_id AS TEXT) = :cost_center_id)
      AND (:billing_currency IS NULL OR r.billing_currency = :billing_currency)
    GROUP BY 1
    ORDER BY effective_cost DESC, dim_key ASC
    """
).bindparams(
    bindparam("dimension", type_=String),
    bindparam("start_date", type_=Date),
    bindparam("end_date", type_=Date),
    bindparam("provider_key", type_=String),
    bindparam("sub_account_id", type_=String),
    bindparam("region_id", type_=String),
    bindparam("cost_center_id", type_=String),
    bindparam("billing_currency", type_=String),
)

_RESOURCE_BREAKDOWN_SQL = text(
    """
    SELECT
        COALESCE(NULLIF(c.resource_id, ''), c.service_name || ' (account-level)') AS dim_key,
        COALESCE(SUM(c.billed_cost_normalized), 0) AS billed_cost,
        COALESCE(SUM(c.effective_cost_normalized), 0) AS effective_cost,
        COUNT(*) AS record_count
    FROM canonical_cost_records c
    WHERE c.organization_id = :org_id
      AND c.is_active_snapshot = true
      AND (:start_date IS NULL OR (c.charge_period_start AT TIME ZONE 'UTC')::date >= :start_date)
      AND (:end_date IS NULL OR (c.charge_period_start AT TIME ZONE 'UTC')::date <= :end_date)
      AND (:provider_key IS NULL OR c.provider_key = :provider_key)
      AND (:sub_account_id IS NULL OR c.sub_account_id = :sub_account_id)
      AND (:region_id IS NULL OR c.region_id = :region_id)
      AND (:cost_center_id IS NULL OR CAST(c.cost_center_id AS TEXT) = :cost_center_id)
      AND (:billing_currency IS NULL OR c.billing_currency = :billing_currency)
    GROUP BY 1
    ORDER BY effective_cost DESC, dim_key ASC
    """
).bindparams(
    bindparam("start_date", type_=Date),
    bindparam("end_date", type_=Date),
    bindparam("provider_key", type_=String),
    bindparam("sub_account_id", type_=String),
    bindparam("region_id", type_=String),
    bindparam("cost_center_id", type_=String),
    bindparam("billing_currency", type_=String),
)

_COUNT_RECORDS_SQL = text(
    """
    SELECT COUNT(*)
    FROM canonical_cost_records c
    WHERE c.organization_id = :org_id
      AND c.is_active_snapshot = true
      AND (:start_date IS NULL OR (c.charge_period_start AT TIME ZONE 'UTC')::date >= :start_date)
      AND (:end_date IS NULL OR (c.charge_period_start AT TIME ZONE 'UTC')::date <= :end_date)
      AND (:provider_key IS NULL OR c.provider_key = :provider_key)
      AND (:service_name IS NULL OR c.service_name = :service_name)
      AND (:sub_account_id IS NULL OR c.sub_account_id = :sub_account_id)
      AND (:region_id IS NULL OR c.region_id = :region_id)
      AND (:cost_center_id IS NULL OR CAST(c.cost_center_id AS TEXT) = :cost_center_id)
      AND (:billing_currency IS NULL OR c.billing_currency = :billing_currency)
    """
).bindparams(
    bindparam("start_date", type_=Date),
    bindparam("end_date", type_=Date),
    bindparam("provider_key", type_=String),
    bindparam("service_name", type_=String),
    bindparam("sub_account_id", type_=String),
    bindparam("region_id", type_=String),
    bindparam("cost_center_id", type_=String),
    bindparam("billing_currency", type_=String),
)

_LIST_RECORDS_SQL = text(
    """
    SELECT
        c.id,
        c.import_job_id,
        c.raw_file_id,
        r.original_filename,
        c.source_row_ref,
        c.billing_period_start,
        c.charge_period_start,
        c.provider_key,
        c.billing_account_id,
        c.sub_account_id,
        c.sub_account_name,
        c.service_category,
        c.service_name,
        c.charge_category,
        c.charge_description,
        c.sku_id,
        c.usage_quantity,
        c.usage_unit,
        c.region_id,
        c.resource_id,
        c.resource_name,
        c.billing_currency,
        c.billed_cost,
        c.effective_cost,
        c.billed_cost_normalized,
        c.effective_cost_normalized,
        c.amortization_status,
        c.tags,
        c.provider_extensions
    FROM canonical_cost_records c
    LEFT JOIN raw_billing_files r
      ON r.id = c.raw_file_id
     AND r.organization_id = c.organization_id
    WHERE c.organization_id = :org_id
      AND c.is_active_snapshot = true
      AND (:start_date IS NULL OR (c.charge_period_start AT TIME ZONE 'UTC')::date >= :start_date)
      AND (:end_date IS NULL OR (c.charge_period_start AT TIME ZONE 'UTC')::date <= :end_date)
      AND (:provider_key IS NULL OR c.provider_key = :provider_key)
      AND (:service_name IS NULL OR c.service_name = :service_name)
      AND (:sub_account_id IS NULL OR c.sub_account_id = :sub_account_id)
      AND (:region_id IS NULL OR c.region_id = :region_id)
      AND (:cost_center_id IS NULL OR CAST(c.cost_center_id AS TEXT) = :cost_center_id)
      AND (:billing_currency IS NULL OR c.billing_currency = :billing_currency)
    ORDER BY c.charge_period_start DESC, c.effective_cost_normalized DESC, c.id ASC
    LIMIT :limit OFFSET :offset
    """
).bindparams(
    bindparam("start_date", type_=Date),
    bindparam("end_date", type_=Date),
    bindparam("provider_key", type_=String),
    bindparam("service_name", type_=String),
    bindparam("sub_account_id", type_=String),
    bindparam("region_id", type_=String),
    bindparam("cost_center_id", type_=String),
    bindparam("billing_currency", type_=String),
)

_ACTIVE_PARQUET_SQL = text(
    """
    SELECT canonical_parquet_uri
    FROM billing_import_jobs
    WHERE organization_id = :org_id
      AND is_active_snapshot = true
      AND status = 'completed'
      AND canonical_parquet_uri IS NOT NULL
      AND (:provider_key IS NULL OR provider_key = :provider_key)
    """
).bindparams(bindparam("provider_key", type_=String))


async def fetch_summary_totals(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    start_date: date | None,
    end_date: date | None,
    provider_key: str | None,
    sub_account_id: str | None = None,
    region_id: str | None = None,
    cost_center_id: str | None = None,
    billing_currency: str | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "org_id": organization_id,
        "start_date": start_date,
        "end_date": end_date,
        "provider_key": provider_key or None,
        "sub_account_id": sub_account_id or None,
        "region_id": region_id or None,
        "cost_center_id": cost_center_id or None,
        "billing_currency": billing_currency.upper() if billing_currency else None,
    }
    row = (await session.execute(_SUMMARY_SQL, params)).mappings().one()
    providers = [dict(r) for r in (await session.execute(_PROVIDER_TOTALS_SQL, params)).mappings()]
    periods = [dict(r) for r in (await session.execute(_BILLING_PERIODS_SQL, params)).mappings()]

    return {
        "min_date": row["min_date"],
        "max_date": row["max_date"],
        "total_billed": Decimal(row["total_billed"]),
        "total_effective": Decimal(row["total_effective"]),
        "total_records": int(row["total_records"]),
        "providers": providers,
        "periods": periods,
    }


async def fetch_timeseries(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    start_date: date | None,
    end_date: date | None,
    provider_key: str | None,
    sub_account_id: str | None = None,
    region_id: str | None = None,
    cost_center_id: str | None = None,
    billing_currency: str | None = None,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "org_id": organization_id,
        "start_date": start_date,
        "end_date": end_date,
        "provider_key": provider_key or None,
        "sub_account_id": sub_account_id or None,
        "region_id": region_id or None,
        "cost_center_id": cost_center_id or None,
        "billing_currency": billing_currency.upper() if billing_currency else None,
    }
    res = await session.execute(_TIMESERIES_SQL, params)
    return [dict(r) for r in res.mappings().all()]


async def fetch_breakdown(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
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
) -> tuple[list[dict[str, Any]], int, Decimal, Decimal]:
    base_params: dict[str, Any] = {
        "org_id": organization_id,
        "start_date": start_date,
        "end_date": end_date,
        "provider_key": provider_key or None,
        "sub_account_id": sub_account_id or None,
        "region_id": region_id or None,
        "cost_center_id": cost_center_id or None,
        "billing_currency": billing_currency.upper() if billing_currency else None,
    }
    if dimension == "resource_id":
        exec_res = await session.execute(_RESOURCE_BREAKDOWN_SQL, base_params)
        rows = [dict(r) for r in exec_res.mappings()]
    else:
        rows = [
            dict(r)
            for r in (
                await session.execute(
                    _ROLLUP_BREAKDOWN_SQL, {**base_params, "dimension": dimension}
                )
            ).mappings()
        ]

    total_count = len(rows)
    total_billed = sum((Decimal(r["billed_cost"]) for r in rows), Decimal("0"))
    total_effective = sum((Decimal(r["effective_cost"]) for r in rows), Decimal("0"))
    paged = rows[offset : offset + limit]
    return paged, total_count, total_billed, total_effective


async def fetch_canonical_records(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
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
) -> tuple[list[dict[str, Any]], int]:
    base_params: dict[str, Any] = {
        "org_id": organization_id,
        "start_date": start_date,
        "end_date": end_date,
        "provider_key": provider_key or None,
        "service_name": service_name or None,
        "sub_account_id": sub_account_id or None,
        "region_id": region_id or None,
        "cost_center_id": cost_center_id or None,
        "billing_currency": billing_currency.upper() if billing_currency else None,
    }
    total = int((await session.execute(_COUNT_RECORDS_SQL, base_params)).scalar_one() or 0)
    res = await session.execute(
        _LIST_RECORDS_SQL,
        {**base_params, "limit": limit, "offset": offset},
    )
    return [dict(row) for row in res.mappings().all()], total


async def list_active_parquet_uris(
    session: AsyncSession, organization_id: uuid.UUID, provider_key: str | None = None
) -> list[str]:
    res = await session.execute(
        _ACTIVE_PARQUET_SQL,
        {"org_id": organization_id, "provider_key": provider_key or None},
    )
    return [str(r[0]) for r in res.all() if r[0]]
