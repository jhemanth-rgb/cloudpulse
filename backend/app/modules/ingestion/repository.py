import json
import uuid
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.connections.models import CloudAccount
from app.modules.ingestion.models import (
    BillingImportJob,
    CostCenterRule,
    FxRate,
    RawBillingFile,
)

CANONICAL_COPY_COLUMNS = [
    "organization_id",
    "id",
    "import_job_id",
    "raw_file_id",
    "source_row_ref",
    "idempotency_hash",
    "schema_version",
    "billing_period_start",
    "billing_period_end",
    "charge_period_start",
    "charge_period_end",
    "provider_key",
    "service_provider_name",
    "publisher_name",
    "billing_account_id",
    "billing_account_name",
    "sub_account_id",
    "sub_account_name",
    "service_category",
    "service_name",
    "charge_category",
    "charge_description",
    "sku_id",
    "usage_quantity",
    "usage_unit",
    "region_id",
    "region_name",
    "resource_id",
    "resource_name",
    "resource_type",
    "cost_center_id",
    "billing_currency",
    "billed_cost",
    "effective_cost",
    "list_cost",
    "contracted_cost",
    "normalized_currency",
    "fx_rate_applied",
    "billed_cost_normalized",
    "effective_cost_normalized",
    "amortization_status",
    "tags",
    "provider_extensions",
    "is_active_snapshot",
]


async def create_import_job(session: AsyncSession, job: BillingImportJob) -> BillingImportJob:
    session.add(job)
    await session.flush()
    return job


async def get_import_job(
    session: AsyncSession, *, organization_id: uuid.UUID, job_id: uuid.UUID
) -> BillingImportJob | None:
    stmt = select(BillingImportJob).where(
        BillingImportJob.organization_id == organization_id,
        BillingImportJob.id == job_id,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def claim_import_job_for_execution(
    session: AsyncSession, *, organization_id: uuid.UUID, job_id: uuid.UUID
) -> BillingImportJob | None:
    """Atomically claim a queued/failed import job under RLS to prevent duplicate execution."""
    from app.core.database import set_tenant_context

    await set_tenant_context(session, organization_id)
    claimed = (
        await session.execute(
            text(
                """
                UPDATE billing_import_jobs
                SET status = 'validating',
                    started_at = COALESCE(started_at, now()),
                    completed_at = NULL,
                    error_detail = NULL
                WHERE id = :job_id
                  AND organization_id = :org_id
                  AND status IN ('queued', 'failed')
                RETURNING id
                """
            ),
            {"job_id": job_id, "org_id": organization_id},
        )
    ).scalar_one_or_none()
    if claimed is None:
        return None
    await session.commit()
    await set_tenant_context(session, organization_id)
    job = await get_import_job(session, organization_id=organization_id, job_id=job_id)
    if job is not None:
        await session.refresh(job)
    return job


async def list_import_jobs(
    session: AsyncSession, *, organization_id: uuid.UUID, limit: int = 50, offset: int = 0
) -> tuple[list[tuple[BillingImportJob, RawBillingFile | None]], int]:
    count_stmt = select(func.count(BillingImportJob.id)).where(
        BillingImportJob.organization_id == organization_id
    )
    total = int((await session.execute(count_stmt)).scalar_one())

    stmt = (
        select(BillingImportJob, RawBillingFile)
        .outerjoin(RawBillingFile, RawBillingFile.id == BillingImportJob.raw_file_id)
        .where(BillingImportJob.organization_id == organization_id)
        .order_by(BillingImportJob.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(stmt)).all()
    return [(r[0], r[1]) for r in rows], total


async def get_raw_file_by_checksum(
    session: AsyncSession, *, organization_id: uuid.UUID, sha256_checksum: str
) -> RawBillingFile | None:
    stmt = select(RawBillingFile).where(
        RawBillingFile.organization_id == organization_id,
        RawBillingFile.sha256_checksum == sha256_checksum,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def has_completed_job_for_raw_file(
    session: AsyncSession, *, organization_id: uuid.UUID, raw_file_id: uuid.UUID
) -> bool:
    stmt = select(func.count(BillingImportJob.id)).where(
        BillingImportJob.organization_id == organization_id,
        BillingImportJob.raw_file_id == raw_file_id,
        BillingImportJob.status == "completed",
    )
    return int((await session.execute(stmt)).scalar_one()) > 0


async def create_raw_file(session: AsyncSession, raw_file: RawBillingFile) -> RawBillingFile:
    session.add(raw_file)
    await session.flush()
    return raw_file


async def load_fx_rate_lookup(session: AsyncSession) -> dict[tuple[str, str], Decimal]:
    """Load latest available FX rates into memory for deterministic normalization."""
    stmt = select(FxRate).order_by(FxRate.rate_date.asc())
    rows = (await session.execute(stmt)).scalars().all()
    rates: dict[tuple[str, str], Decimal] = {}
    for row in rows:
        base = str(row.base_currency).strip().upper()
        quote = str(row.quote_currency).strip().upper()
        rates[(base, quote)] = row.rate
    return rates


async def load_active_cost_center_rules(
    session: AsyncSession, organization_id: uuid.UUID
) -> list[CostCenterRule]:
    stmt = (
        select(CostCenterRule)
        .where(
            CostCenterRule.organization_id == organization_id,
            CostCenterRule.is_active.is_(True),
        )
        .order_by(CostCenterRule.priority.asc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def acquire_period_advisory_lock(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    provider_key: str,
    billing_period_start: date,
) -> None:
    """Serialize concurrent open-month snapshot swaps for the same org/provider/period."""
    lock_key = f"{organization_id}:{provider_key}:{billing_period_start.isoformat()}"
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:lk))"),
        {"lk": lock_key},
    )


async def supersede_open_month_snapshots(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    provider_key: str,
    billing_period_start: date,
    record_provider_keys: list[str] | None = None,
) -> int:
    """Deactivate prior open-month snapshots and return next snapshot_version."""
    target_record_providers = sorted(set(record_provider_keys or [provider_key]))
    res = await session.execute(
        text(
            """
            SELECT COALESCE(MAX(snapshot_version), 0) AS max_ver
            FROM billing_import_jobs
            WHERE organization_id = :org_id
              AND provider_key = :provider_key
              AND billing_period_start = :bp_start
            """
        ),
        {
            "org_id": organization_id,
            "provider_key": provider_key,
            "bp_start": billing_period_start,
        },
    )
    max_ver = int(res.scalar_one() or 0)

    await session.execute(
        text(
            """
            UPDATE billing_import_jobs
            SET is_active_snapshot = false
            WHERE organization_id = :org_id
              AND provider_key = :provider_key
              AND billing_period_start = :bp_start
              AND is_active_snapshot = true
            """
        ),
        {
            "org_id": organization_id,
            "provider_key": provider_key,
            "bp_start": billing_period_start,
        },
    )

    await session.execute(
        text(
            """
            UPDATE canonical_cost_records
            SET is_active_snapshot = false
            WHERE organization_id = :org_id
              AND provider_key = ANY(:record_providers)
              AND billing_period_start >= :bp_start_ts
              AND billing_period_start < (:bp_start_ts + INTERVAL '1 month')
              AND is_active_snapshot = true
            """
        ),
        {
            "org_id": organization_id,
            "record_providers": target_record_providers,
            "bp_start_ts": datetime.combine(billing_period_start, time.min, tzinfo=UTC),
        },
    )

    return max_ver + 1


_CANONICAL_INSERT_SQL = (
    "INSERT INTO canonical_cost_records ("
    "organization_id, id, import_job_id, raw_file_id, source_row_ref, idempotency_hash, "
    "schema_version, billing_period_start, billing_period_end, charge_period_start, "
    "charge_period_end, provider_key, service_provider_name, publisher_name, billing_account_id, "
    "billing_account_name, sub_account_id, sub_account_name, service_category, service_name, "
    "charge_category, charge_description, sku_id, usage_quantity, usage_unit, region_id, "
    "region_name, resource_id, resource_name, resource_type, cost_center_id, billing_currency, "
    "billed_cost, effective_cost, list_cost, contracted_cost, normalized_currency, "
    "fx_rate_applied, billed_cost_normalized, effective_cost_normalized, amortization_status, "
    "tags, provider_extensions, is_active_snapshot"
    ") VALUES ("
    "$1, $2, $3, $4, $5, $6, $7, $8, $9, $10, "
    "$11, $12, $13, $14, $15, $16, $17, $18, $19, $20, "
    "$21, $22, $23, $24, $25, $26, $27, $28, $29, $30, "
    "$31, $32, $33, $34, $35, $36, $37, $38, $39, $40, "
    "$41, $42::jsonb, $43::jsonb, $44"
    ")"
)


async def copy_canonical_records_batch(
    session: AsyncSession, records: list[tuple[Any, ...]]
) -> None:
    """High-throughput pipelined asyncpg INSERT enforcing PostgreSQL FORCE ROW LEVEL SECURITY."""
    if not records:
        return
    sa_conn = await session.connection()
    raw_conn = await sa_conn.get_raw_connection()
    asyncpg_conn = raw_conn.driver_connection
    assert asyncpg_conn is not None
    await asyncpg_conn.executemany(_CANONICAL_INSERT_SQL, records)


async def rebuild_daily_rollups_for_job_range(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    provider_keys: list[str],
    min_usage_date: date,
    max_usage_date: date,
    latest_job_id: uuid.UUID,
) -> None:
    """Atomically rebuild cost_daily_rollups from active canonical_cost_records."""
    targets = sorted(set(provider_keys))
    await session.execute(
        text(
            """
            DELETE FROM cost_daily_rollups
            WHERE organization_id = :org_id
              AND provider_key = ANY(:provider_keys)
              AND usage_date BETWEEN :min_d AND :max_d
            """
        ),
        {
            "org_id": organization_id,
            "provider_keys": targets,
            "min_d": min_usage_date,
            "max_d": max_usage_date,
        },
    )

    await session.execute(
        text(
            """
            INSERT INTO cost_daily_rollups (
                organization_id,
                usage_date,
                provider_key,
                sub_account_id,
                service_category,
                service_name,
                charge_category,
                region_id,
                cost_center_id,
                billing_currency,
                normalized_currency,
                billed_cost_normalized,
                effective_cost_normalized,
                usage_quantity_sum,
                record_count,
                import_job_id
            )
            SELECT
                organization_id,
                (charge_period_start AT TIME ZONE 'UTC')::date AS usage_date,
                provider_key,
                COALESCE(sub_account_id, '') AS sub_account_id,
                service_category,
                service_name,
                charge_category,
                COALESCE(region_id, 'global') AS region_id,
                cost_center_id,
                billing_currency,
                normalized_currency,
                SUM(billed_cost_normalized) AS billed_cost_normalized,
                SUM(effective_cost_normalized) AS effective_cost_normalized,
                SUM(usage_quantity) AS usage_quantity_sum,
                COUNT(*) AS record_count,
                :latest_job_id AS import_job_id
            FROM canonical_cost_records
            WHERE organization_id = :org_id
              AND provider_key = ANY(:provider_keys)
              AND is_active_snapshot = true
              AND (charge_period_start AT TIME ZONE 'UTC')::date BETWEEN :min_d AND :max_d
            GROUP BY
                organization_id,
                (charge_period_start AT TIME ZONE 'UTC')::date,
                provider_key,
                COALESCE(sub_account_id, ''),
                service_category,
                service_name,
                charge_category,
                COALESCE(region_id, 'global'),
                cost_center_id,
                billing_currency,
                normalized_currency
            """
        ),
        {
            "org_id": organization_id,
            "provider_keys": targets,
            "min_d": min_usage_date,
            "max_d": max_usage_date,
            "latest_job_id": latest_job_id,
        },
    )


async def verify_job_billed_sum(
    session: AsyncSession, *, organization_id: uuid.UUID, import_job_id: uuid.UUID
) -> tuple[Decimal, Decimal, int]:
    res = await session.execute(
        text(
            """
            SELECT
                COALESCE(SUM(billed_cost), 0),
                COALESCE(SUM(effective_cost), 0),
                COUNT(*)
            FROM canonical_cost_records
            WHERE organization_id = :org_id
              AND import_job_id = :job_id
              AND is_active_snapshot = true
            """
        ),
        {"org_id": organization_id, "job_id": import_job_id},
    )
    row = res.one()
    return Decimal(row[0]), Decimal(row[1]), int(row[2])


async def upsert_discovered_accounts(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    connection_id: uuid.UUID | None,
    accounts: set[tuple[str, str, str, str | None]],
) -> None:
    for provider_key, billing_acct, sub_acct, acct_name in accounts:
        stmt = (
            pg_insert(CloudAccount)
            .values(
                organization_id=organization_id,
                connection_id=connection_id,
                provider_key=provider_key,
                billing_account_id=billing_acct,
                sub_account_id=sub_acct or "",
                account_name=acct_name,
            )
            .on_conflict_do_update(
                constraint="uq_cloud_account_scope",
                set_={
                    "account_name": acct_name or CloudAccount.account_name,
                    "last_seen_at": func.now(),
                },
            )
        )
        await session.execute(stmt)


async def get_active_freshness_rows(
    session: AsyncSession, organization_id: uuid.UUID
) -> list[BillingImportJob]:
    stmt = (
        select(BillingImportJob)
        .where(
            BillingImportJob.organization_id == organization_id,
            BillingImportJob.status == "completed",
            BillingImportJob.is_active_snapshot.is_(True),
        )
        .order_by(BillingImportJob.provider_key.asc(), BillingImportJob.completed_at.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


def serialize_json_for_copy(obj: dict[str, Any]) -> str:
    return json.dumps(obj, separators=(",", ":"), default=str)
