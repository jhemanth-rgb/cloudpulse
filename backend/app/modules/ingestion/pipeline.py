import json
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import polars as pl
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import set_tenant_context
from app.core.logging import get_logger
from app.core.redis import get_redis_client
from app.core.storage import StorageBackend, get_storage_backend
from app.modules.audit import service as audit_service
from app.modules.ingestion import repository
from app.modules.ingestion.adapters.base import (
    CanonicalRecordDraft,
    build_idempotency_hash,
)
from app.modules.ingestion.adapters.registry import detect_schema_adapter
from app.modules.ingestion.models import BillingImportJob, CostCenterRule, RawBillingFile
from app.modules.ingestion.sanitizer import sanitize_filename
from app.modules.ingestion.validator import (
    FileFormat,
    UploadValidationError,
    detect_file_format_from_name,
    validate_file_on_disk,
)
from app.modules.organizations import repository as org_repository

logger = get_logger("cloudpulse.ingestion.pipeline")

BATCH_CHUNK_SIZE = 25_000


def _match_cost_center(
    draft: CanonicalRecordDraft, rules: list[CostCenterRule]
) -> uuid.UUID | None:
    for rule in rules:
        logic = rule.match_logic or {}
        if "provider" in logic and logic["provider"] != draft.provider_key:
            continue
        if "sub_account_id" in logic and logic["sub_account_id"] != draft.sub_account_id:
            continue
        if "service_name" in logic and logic["service_name"] != draft.service_name:
            continue
        if "tag_key" in logic:
            tag_key = str(logic["tag_key"]).lower()
            if tag_key not in draft.tags:
                continue
            if "tag_value" in logic and draft.tags[tag_key] != str(logic["tag_value"]):
                continue
        return rule.cost_center_id
    return None


def _resolve_fx_rate(
    billing_currency: str,
    target_currency: str,
    fx_rates: dict[tuple[str, str], Decimal],
) -> Decimal:
    src = billing_currency.upper()
    dst = target_currency.upper()
    if src == dst:
        return Decimal("1.00000000")
    if (src, dst) in fx_rates:
        return fx_rates[(src, dst)]
    if (dst, src) in fx_rates and fx_rates[(dst, src)] > 0:
        return (Decimal("1") / fx_rates[(dst, src)]).quantize(
            Decimal("0.00000001"), rounding=ROUND_HALF_UP
        )
    # Triangulate via USD when both pairs exist
    if (src, "USD") in fx_rates and ("USD", dst) in fx_rates:
        return (fx_rates[(src, "USD")] * fx_rates[("USD", dst)]).quantize(
            Decimal("0.00000001"), rounding=ROUND_HALF_UP
        )
    return Decimal("1.00000000")


def _write_canonical_parquet(records: list[dict[str, object]], out_path: Path) -> None:
    """Persist normalized canonical records as compressed Apache Parquet for DuckDB queries."""
    if not records:
        return
    df = pl.DataFrame(records)
    df.write_parquet(out_path, compression="snappy")


async def run_ingestion_job(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    job_id: uuid.UUID,
    staging_key: str,
    original_filename: str,
    provider_hint: str = "auto",
    storage: StorageBackend | None = None,
    uploaded_by: uuid.UUID | None = None,
) -> BillingImportJob:
    """Execute full VALIDATE -> PARSE -> NORMALIZE -> DEDUPLICATE -> STORE -> AGGREGATE pipeline."""
    settings = get_settings()
    storage_backend = storage or get_storage_backend()

    await set_tenant_context(session, organization_id)
    existing = await repository.get_import_job(
        session, organization_id=organization_id, job_id=job_id
    )
    if existing is None:
        raise ValueError(f"BillingImportJob {job_id} not found for org {organization_id}")
    if existing.status in {"completed", "duplicate_skipped"}:
        return existing

    # Atomically transition queued/failed -> validating so concurrent workers cannot double-run
    job = await repository.claim_import_job_for_execution(
        session, organization_id=organization_id, job_id=job_id
    )
    await set_tenant_context(session, organization_id)
    if job is None:
        latest = await repository.get_import_job(
            session, organization_id=organization_id, job_id=job_id
        )
        if latest is None:
            raise ValueError(f"BillingImportJob {job_id} not found for org {organization_id}")
        logger.info(
            "ingestion_job_claim_skipped",
            job_id=str(job_id),
            organization_id=str(organization_id),
            current_status=latest.status,
        )
        return latest

    org = await org_repository.get_organization_by_id(session, organization_id)
    reporting_currency = str(org.reporting_currency).strip().upper() if org else "USD"

    try:
        file_format: FileFormat = detect_file_format_from_name(original_filename)

        with tempfile.TemporaryDirectory(prefix="cp_ingest_") as tmpdir:
            tmp = Path(tmpdir)
            safe_local_name = sanitize_filename(original_filename)
            staged_local = tmp / safe_local_name
            storage_backend.download_to_path(staging_key, staged_local)

            extracted_csv = tmp / "extracted.csv" if file_format == "csv_gz" else None
            checksum, compressed_size, _ = validate_file_on_disk(
                staged_local,
                expected_format=file_format,
                extracted_csv_dest=extracted_csv,
            )

            # 1. File-level SHA-256 idempotency check
            existing_raw = await repository.get_raw_file_by_checksum(
                session, organization_id=organization_id, sha256_checksum=checksum
            )
            if existing_raw is not None and await repository.has_completed_job_for_raw_file(
                session, organization_id=organization_id, raw_file_id=existing_raw.id
            ):
                job.raw_file_id = existing_raw.id
                job.status = "duplicate_skipped"
                job.is_active_snapshot = False
                job.completed_at = datetime.now(UTC)
                job.data_completeness_flags = {
                    "duplicate_of_raw_file_id": str(existing_raw.id),
                    "sha256_checksum": checksum,
                }
                await audit_service.record_event(
                    session,
                    organization_id=organization_id,
                    actor_user_id=uploaded_by,
                    action="ingestion.duplicate_skipped",
                    resource_type="billing_import_job",
                    resource_id=str(job.id),
                    details={"sha256": checksum, "existing_raw_file_id": str(existing_raw.id)},
                )
                storage_backend.delete_object(staging_key)
                await session.commit()
                return job

            # 2. PARSE with Polars LazyFrame
            job.status = "parsing"
            await session.commit()
            await set_tenant_context(session, organization_id)

            parse_target = extracted_csv if extracted_csv is not None else staged_local
            if file_format == "parquet":
                lf = pl.scan_parquet(parse_target)
            else:
                # Read CSV columns strictly as strings to protect leading zeros and exact decimals
                lf = pl.scan_csv(parse_target, infer_schema_length=0, ignore_errors=False)

            columns = list(lf.collect_schema().names())
            adapter = detect_schema_adapter(columns, provider_hint=provider_hint)

            row_count = int(lf.select(pl.len()).collect().item())
            if row_count == 0:
                raise UploadValidationError("EMPTY_DATASET", "Billing file contains 0 data rows.")
            if row_count > settings.max_rows_per_import:
                raise UploadValidationError(
                    "ROW_LIMIT_EXCEEDED",
                    f"Row count {row_count} exceeds max {settings.max_rows_per_import} rows.",
                )

            job.rows_read = row_count

            # Copy validated raw file to immutable archive if not already present
            if existing_raw is None:
                raw_key = storage_backend.build_raw_key(organization_id, job.id, original_filename)
                raw_uri = storage_backend.copy_object(staging_key, raw_key)
                raw_record = RawBillingFile(
                    organization_id=organization_id,
                    connection_id=job.connection_id,
                    original_filename=original_filename,
                    storage_uri=raw_uri,
                    file_format=file_format,
                    detected_schema=adapter.schema_name,
                    file_size_bytes=compressed_size,
                    sha256_checksum=checksum,
                    uploaded_by=uploaded_by,
                )
                await repository.create_raw_file(session, raw_record)
                raw_file_id = raw_record.id
            else:
                raw_file_id = existing_raw.id

            job.raw_file_id = raw_file_id

            # 3. NORMALIZE & DEDUPLICATE
            job.status = "normalizing"
            await session.commit()
            await set_tenant_context(session, organization_id)

            fx_rates = await repository.load_fx_rate_lookup(session)
            cc_rules = await repository.load_active_cost_center_rules(session, organization_id)

            drafts: list[CanonicalRecordDraft] = []
            seen_hashes: set[str] = set()
            raw_billed_sum = Decimal("0")
            raw_effective_sum = Decimal("0")
            discovered_accounts: set[tuple[str, str, str, str | None]] = set()
            parquet_export_rows: list[dict[str, object]] = []
            copy_tuples: list[tuple[object, ...]] = []

            offset = 0
            while offset < row_count:
                chunk_df = lf.slice(offset, BATCH_CHUNK_SIZE).collect()
                for local_idx, raw_row in enumerate(chunk_df.iter_rows(named=True)):
                    global_idx = offset + local_idx + 1
                    draft = adapter.map_row(raw_row, global_idx)
                    row_hash = build_idempotency_hash(
                        organization_id=organization_id,
                        provider_key=draft.provider_key,
                        billing_period_start=draft.billing_period_start,
                        charge_period_start=draft.charge_period_start,
                        sub_account_id=draft.sub_account_id,
                        sku_id=draft.sku_id,
                        resource_id=draft.resource_id,
                        source_row_ref=draft.source_row_ref,
                    )
                    if row_hash in seen_hashes:
                        continue
                    seen_hashes.add(row_hash)

                    fx = _resolve_fx_rate(draft.billing_currency, reporting_currency, fx_rates)
                    billed_norm = (draft.billed_cost * fx).quantize(
                        Decimal("0.000001"), rounding=ROUND_HALF_UP
                    )
                    eff_norm = (draft.effective_cost * fx).quantize(
                        Decimal("0.000001"), rounding=ROUND_HALF_UP
                    )
                    cc_id = _match_cost_center(draft, cc_rules)

                    raw_billed_sum += draft.billed_cost
                    raw_effective_sum += draft.effective_cost
                    drafts.append(draft)

                    discovered_accounts.add(
                        (
                            draft.provider_key,
                            draft.billing_account_id,
                            draft.sub_account_id or "",
                            draft.sub_account_name,
                        )
                    )

                    rec_id = uuid.uuid4()
                    copy_tuples.append(
                        (
                            organization_id,
                            rec_id,
                            job.id,
                            raw_file_id,
                            draft.source_row_ref,
                            row_hash,
                            "cp_v1_focus_1_2",
                            draft.billing_period_start,
                            draft.billing_period_end,
                            draft.charge_period_start,
                            draft.charge_period_end,
                            draft.provider_key,
                            draft.service_provider_name,
                            draft.publisher_name,
                            draft.billing_account_id,
                            draft.billing_account_name,
                            draft.sub_account_id,
                            draft.sub_account_name,
                            draft.service_category,
                            draft.service_name,
                            draft.charge_category,
                            draft.charge_description,
                            draft.sku_id,
                            draft.usage_quantity,
                            draft.usage_unit,
                            draft.region_id,
                            draft.region_name,
                            draft.resource_id,
                            draft.resource_name,
                            draft.resource_type,
                            cc_id,
                            draft.billing_currency,
                            draft.billed_cost,
                            draft.effective_cost,
                            draft.list_cost,
                            draft.contracted_cost,
                            reporting_currency,
                            fx,
                            billed_norm,
                            eff_norm,
                            draft.amortization_status,
                            repository.serialize_json_for_copy(draft.tags),
                            repository.serialize_json_for_copy(draft.provider_extensions),
                            True,
                        )
                    )

                    parquet_export_rows.append(
                        {
                            "organization_id": str(organization_id),
                            "id": str(rec_id),
                            "import_job_id": str(job.id),
                            "source_row_ref": draft.source_row_ref,
                            "billing_period_start": draft.billing_period_start.isoformat(),
                            "charge_period_start": draft.charge_period_start.isoformat(),
                            "usage_date": draft.charge_period_start.date().isoformat(),
                            "provider_key": draft.provider_key,
                            "sub_account_id": draft.sub_account_id or "",
                            "service_category": draft.service_category,
                            "service_name": draft.service_name,
                            "charge_category": draft.charge_category,
                            "region_id": draft.region_id or "global",
                            "resource_id": draft.resource_id or "",
                            "billing_currency": draft.billing_currency,
                            "normalized_currency": reporting_currency,
                            "billed_cost": float(draft.billed_cost),
                            "effective_cost": float(draft.effective_cost),
                            "billed_cost_normalized": float(billed_norm),
                            "effective_cost_normalized": float(eff_norm),
                            "amortization_status": draft.amortization_status,
                            "tags_json": json.dumps(draft.tags),
                            "provider_extensions_json": json.dumps(
                                draft.provider_extensions, default=str
                            ),
                        }
                    )
                offset += BATCH_CHUNK_SIZE

            meta = adapter.describe_metadata(columns, drafts)
            bp_start_date = min(d.billing_period_start.date() for d in drafts)
            bp_end_date = max(d.billing_period_end.date() for d in drafts)
            min_usage_date = min(d.charge_period_start.date() for d in drafts)
            max_usage_date = max(d.charge_period_start.date() for d in drafts)

            observed_days = {d.charge_period_start.date() for d in drafts}
            missing_days: list[str] = []
            cursor_d = min_usage_date
            while cursor_d <= max_usage_date and len(missing_days) < 31:
                if cursor_d not in observed_days:
                    missing_days.append(cursor_d.isoformat())
                cursor_d += timedelta(days=1)

            # 4. Write Canonical Parquet archive to Object Storage
            job.status = "storing"
            parquet_local = tmp / f"job-{job.id}.parquet"
            _write_canonical_parquet(parquet_export_rows, parquet_local)
            parquet_key = storage_backend.build_canonical_parquet_key(
                organization_id,
                meta.provider_key,
                bp_start_date.strftime("%Y-%m"),
                job.id,
            )
            parquet_uri = storage_backend.upload_from_path(
                parquet_local, parquet_key, content_type="application/vnd.apache.parquet"
            )

            # 5. DEDUPLICATE & STORE atomically inside RLS transaction
            job.provider_key = meta.provider_key
            job.billing_period_start = bp_start_date
            job.billing_period_end = bp_end_date
            job.canonical_parquet_uri = parquet_uri

            await repository.acquire_period_advisory_lock(
                session,
                organization_id=organization_id,
                provider_key=meta.provider_key,
                billing_period_start=bp_start_date,
            )

            distinct_record_providers = sorted({d.provider_key for d in drafts})
            if job.period_status == "open":
                snapshot_ver = await repository.supersede_open_month_snapshots(
                    session,
                    organization_id=organization_id,
                    provider_key=meta.provider_key,
                    billing_period_start=bp_start_date,
                    record_provider_keys=distinct_record_providers,
                )
            else:
                snapshot_ver = 1

            await repository.copy_canonical_records_batch(session, copy_tuples)

            # 6. AGGREGATE & RECONCILE
            job.status = "aggregating"
            await repository.rebuild_daily_rollups_for_job_range(
                session,
                organization_id=organization_id,
                provider_keys=distinct_record_providers,
                min_usage_date=min_usage_date,
                max_usage_date=max_usage_date,
                latest_job_id=job.id,
            )
            await repository.upsert_discovered_accounts(
                session,
                organization_id=organization_id,
                connection_id=job.connection_id,
                accounts=discovered_accounts,
            )

            db_billed, db_effective, db_count = await repository.verify_job_billed_sum(
                session, organization_id=organization_id, import_job_id=job.id
            )
            delta = abs(db_billed - raw_billed_sum).quantize(
                Decimal("0.000001"), rounding=ROUND_HALF_UP
            )
            if raw_billed_sum > 0 and (delta / raw_billed_sum) > Decimal("0.0001"):
                raise RuntimeError(
                    f"Reconciliation tolerance exceeded: raw={raw_billed_sum}, db={db_billed}"
                )

            job.snapshot_version = snapshot_ver
            job.is_active_snapshot = True
            job.rows_inserted = db_count
            job.total_billed_cost = db_billed
            job.total_effective_cost = db_effective
            job.reconciliation_delta = delta
            job.data_completeness_flags = {
                "detected_schema": meta.detected_schema,
                "amortization": meta.amortization_status,
                "has_resource_ids": meta.has_resource_ids,
                "granularity": meta.granularity,
                "missing_days_in_period": missing_days,
                "parity_warnings": meta.parity_warnings,
                "extension_columns_preserved": sorted(meta.extension_columns)[:50],
            }
            job.status = "completed"
            job.completed_at = datetime.now(UTC)

            await audit_service.record_event(
                session,
                organization_id=organization_id,
                actor_user_id=uploaded_by,
                action="ingestion.completed",
                resource_type="billing_import_job",
                resource_id=str(job.id),
                details={
                    "provider_key": meta.provider_key,
                    "detected_schema": meta.detected_schema,
                    "rows_inserted": db_count,
                    "total_billed_cost": str(db_billed),
                    "total_effective_cost": str(db_effective),
                    "reconciliation_delta": str(delta),
                },
            )

            storage_backend.delete_object(staging_key)
            await session.commit()

            # Invalidate org analytics cache cleanly using non-blocking SCAN
            try:
                redis = get_redis_client()
                keys = [
                    k
                    async for k in redis.scan_iter(
                        match=f"cp:v1:org:{organization_id}:*", count=100
                    )
                ]
                if keys:
                    await redis.delete(*keys)
            except Exception as cache_exc:
                logger.warning("cache_invalidation_skipped", error_type=type(cache_exc).__name__)

            logger.info(
                "ingestion_job_completed",
                job_id=str(job.id),
                organization_id=str(organization_id),
                provider_key=meta.provider_key,
                rows_inserted=db_count,
                reconciliation_delta=str(delta),
            )
            return job

    except UploadValidationError as exc:
        await session.rollback()
        await set_tenant_context(session, organization_id)
        failed_job = await repository.get_import_job(
            session, organization_id=organization_id, job_id=job_id
        )
        if failed_job is not None and failed_job.status not in {"completed", "duplicate_skipped"}:
            flags = dict(failed_job.data_completeness_flags or {})
            dispatch_meta = dict(flags.get("dispatch") or {})
            dispatch_meta["dead_letter"] = True
            dispatch_meta["retryable"] = False
            dispatch_meta["failure_code"] = exc.code
            flags["dispatch"] = dispatch_meta
            failed_job.data_completeness_flags = flags
            failed_job.status = "failed"
            failed_job.error_detail = f"{exc.code}: {exc.message}"
            failed_job.completed_at = datetime.now(UTC)
            await audit_service.record_event(
                session,
                organization_id=organization_id,
                actor_user_id=uploaded_by,
                action="ingestion.failed",
                resource_type="billing_import_job",
                resource_id=str(failed_job.id),
                details={"code": exc.code, "dead_letter": True, "retryable": False},
            )
            await session.commit()
        try:
            storage_backend.delete_object(staging_key)
        except Exception as cleanup_exc:
            logger.warning(
                "staging_cleanup_failed",
                job_id=str(job_id),
                error_type=type(cleanup_exc).__name__,
            )
        logger.warning("ingestion_validation_failed", job_id=str(job_id), code=exc.code)
        return failed_job or job
    except Exception as exc:
        await session.rollback()
        await set_tenant_context(session, organization_id)
        failed_job = await repository.get_import_job(
            session, organization_id=organization_id, job_id=job_id
        )
        if failed_job is not None and failed_job.status not in {"completed", "duplicate_skipped"}:
            flags = dict(failed_job.data_completeness_flags or {})
            dispatch_meta = dict(flags.get("dispatch") or {})
            dispatch_meta["last_error"] = type(exc).__name__
            dispatch_meta["retryable"] = True
            flags["dispatch"] = dispatch_meta
            failed_job.data_completeness_flags = flags
            failed_job.status = "failed"
            failed_job.error_detail = str(exc)[:1000]
            failed_job.completed_at = datetime.now(UTC)
            await session.commit()
        logger.exception("ingestion_job_failed", job_id=str(job_id), error=str(exc))
        raise
