import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi import status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import set_tenant_context
from app.core.exceptions import AppError, BadRequestError, ForbiddenError, NotFoundError
from app.core.storage import (
    ObjectNotFoundError,
    StorageOperationNotSupportedError,
    get_storage_backend,
)
from app.dependencies.auth import TenantContext
from app.modules.audit import service as audit_service
from app.modules.connections import repository as connections_repository
from app.modules.ingestion import repository
from app.modules.ingestion.dispatcher import QueueDispatchError, get_ingestion_dispatcher
from app.modules.ingestion.models import BillingImportJob, RawBillingFile
from app.modules.ingestion.queue_contract import BillingImportDispatchPayload
from app.modules.ingestion.sanitizer import sanitize_filename
from app.modules.ingestion.schemas import (
    AuthorizeClientUploadResponse,
    CompleteUploadRequest,
    FreshnessSummaryResponse,
    ImportJobListResponse,
    ImportJobOut,
    PresignUploadRequest,
    PresignUploadResponse,
    ProviderFreshnessItem,
    ReconcileStaleJobsResponse,
)
from app.modules.ingestion.validator import UploadValidationError, detect_file_format_from_name


def _to_job_out(job: BillingImportJob, raw_file: RawBillingFile | None = None) -> ImportJobOut:
    return ImportJobOut(
        id=job.id,
        organization_id=job.organization_id,
        connection_id=job.connection_id,
        raw_file_id=job.raw_file_id,
        provider_key=job.provider_key,
        detected_schema=raw_file.detected_schema if raw_file else None,
        original_filename=raw_file.original_filename if raw_file else None,
        billing_period_start=job.billing_period_start,
        billing_period_end=job.billing_period_end,
        period_status=job.period_status,
        snapshot_version=job.snapshot_version,
        is_active_snapshot=job.is_active_snapshot,
        status=job.status,
        rows_read=job.rows_read,
        rows_inserted=job.rows_inserted,
        total_billed_cost=job.total_billed_cost,
        total_effective_cost=job.total_effective_cost,
        reconciliation_delta=job.reconciliation_delta,
        data_completeness_flags=job.data_completeness_flags,
        canonical_parquet_uri=job.canonical_parquet_uri,
        error_detail=job.error_detail,
        started_at=job.started_at,
        completed_at=job.completed_at,
        created_at=job.created_at,
    )


def _prepare_staging_upload(
    tenant: TenantContext, payload: PresignUploadRequest
) -> tuple[uuid.UUID, str, int]:
    settings = get_settings()
    if payload.file_size_bytes > settings.max_upload_bytes:
        limit = settings.max_upload_bytes
        raise BadRequestError(
            f"File size {payload.file_size_bytes} bytes exceeds maximum {limit} bytes."
        )

    safe_name = sanitize_filename(payload.filename)
    try:
        detect_file_format_from_name(safe_name, payload.content_type)
    except UploadValidationError as exc:
        raise BadRequestError(exc.message, details={"code": exc.code}) from exc

    upload_id = uuid.uuid4()
    key = get_storage_backend().build_staging_key(tenant.organization_id, upload_id, safe_name)
    return upload_id, key, settings.max_upload_bytes


async def authorize_client_upload(
    tenant: TenantContext, payload: PresignUploadRequest
) -> AuthorizeClientUploadResponse:
    """Validate upload constraints and mint deterministic tenant-scoped key for BFF Blob tokens."""
    upload_id, key, max_bytes = _prepare_staging_upload(tenant, payload)
    clean_ct = payload.content_type.split(";")[0].strip().lower()
    return AuthorizeClientUploadResponse(
        upload_id=upload_id,
        organization_id=tenant.organization_id,
        storage_key=key,
        content_type=clean_ct,
        max_upload_bytes=max_bytes,
        expires_in_seconds=300,
    )


async def presign_upload(
    tenant: TenantContext, payload: PresignUploadRequest
) -> PresignUploadResponse:
    upload_id, key, max_bytes = _prepare_staging_upload(tenant, payload)
    storage = get_storage_backend()
    try:
        upload_url = storage.generate_presigned_put_url(
            key, content_type=payload.content_type, expires_seconds=300
        )
    except StorageOperationNotSupportedError as exc:
        raise AppError(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            code="PRESIGNED_URL_UNSUPPORTED",
            message=str(exc),
        ) from exc

    return PresignUploadResponse(
        upload_id=upload_id,
        storage_key=key,
        upload_url=upload_url,
        method="PUT",
        expires_in_seconds=300,
        max_upload_bytes=max_bytes,
    )


async def reconcile_stale_jobs(
    session: AsyncSession, *, stale_minutes: int | None = None
) -> ReconcileStaleJobsResponse:
    """Fail stale uncompleted ingestion jobs per-tenant under FORCE ROW LEVEL SECURITY."""
    settings = get_settings()
    cutoff_mins = (
        stale_minutes if stale_minutes is not None else settings.stale_ingestion_job_minutes
    )
    cutoff = datetime.now(UTC) - timedelta(minutes=cutoff_mins)

    stale_rows = (
        await session.execute(
            text("SELECT job_id, organization_id, status FROM ingestion_list_stale_jobs(:cutoff)"),
            {"cutoff": cutoff},
        )
    ).all()

    reconciled_ids: list[uuid.UUID] = []
    for job_id, org_id, prior_status in stale_rows:
        await set_tenant_context(session, org_id)
        job = await repository.get_import_job(session, organization_id=org_id, job_id=job_id)
        if job is None or job.status in {"completed", "duplicate_skipped", "failed"}:
            continue
        job.status = "failed"
        job.error_detail = (
            f"Background ingestion job timed out before completion (reconciled from {prior_status})"
        )
        job.completed_at = datetime.now(UTC)
        await audit_service.record_event(
            session,
            organization_id=org_id,
            actor_user_id=None,
            action="ingestion.reconciled_stale",
            resource_type="billing_import_job",
            resource_id=str(job.id),
            ip_address=None,
            user_agent="internal-cron",
            details={"prior_status": prior_status, "cutoff": cutoff.isoformat()},
        )
        await session.commit()
        reconciled_ids.append(job.id)

    return ReconcileStaleJobsResponse(
        reconciled_count=len(reconciled_ids),
        cutoff=cutoff,
        job_ids=reconciled_ids,
    )


async def complete_upload(
    session: AsyncSession, tenant: TenantContext, payload: CompleteUploadRequest
) -> ImportJobOut:
    expected_prefix = f"orgs/{tenant.organization_id}/staging/{payload.upload_id}/"
    if not payload.storage_key.startswith(expected_prefix):
        raise BadRequestError("Invalid staging storage key for organization/upload_id.")

    safe_name = sanitize_filename(payload.original_filename)
    try:
        detect_file_format_from_name(safe_name)
    except UploadValidationError as exc:
        raise BadRequestError(exc.message, details={"code": exc.code}) from exc

    storage = get_storage_backend()
    try:
        size_bytes = storage.head_object(payload.storage_key)
    except ObjectNotFoundError as exc:
        raise NotFoundError("Uploaded staging object not found in storage.") from exc

    settings = get_settings()
    if size_bytes <= 0 or size_bytes > settings.max_upload_bytes:
        storage.delete_object(payload.storage_key)
        raise BadRequestError("Uploaded object size violates platform bounds.")

    if payload.connection_id is not None:
        conn = await connections_repository.get_connection_by_id(
            session, organization_id=tenant.organization_id, connection_id=payload.connection_id
        )
        if conn is None:
            raise ForbiddenError("Cloud connection does not belong to the active organization.")

    today = date.today()
    placeholder_start = today.replace(day=1)
    placeholder_end = (
        placeholder_start.replace(year=placeholder_start.year + 1, month=1, day=1)
        if placeholder_start.month == 12
        else placeholder_start.replace(month=placeholder_start.month + 1, day=1)
    )

    job = BillingImportJob(
        organization_id=tenant.organization_id,
        connection_id=payload.connection_id,
        provider_key="pending" if payload.provider_hint == "auto" else payload.provider_hint,
        billing_period_start=placeholder_start,
        billing_period_end=placeholder_end,
        period_status=payload.period_status,
        status="queued",
    )
    await repository.create_import_job(session, job)
    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="ingestion.queued",
        resource_type="billing_import_job",
        resource_id=str(job.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={"filename": safe_name, "size_bytes": size_bytes},
    )
    await session.commit()

    # Dispatch asynchronous background worker job (ARQ locally or Vercel Queues on Vercel)
    dispatch_payload = BillingImportDispatchPayload(
        organization_id=tenant.organization_id,
        job_id=job.id,
        staging_key=payload.storage_key,
        original_filename=safe_name,
        provider_hint=payload.provider_hint,
        uploaded_by=tenant.user.id,
    )
    dispatcher = get_ingestion_dispatcher()
    try:
        await dispatcher.dispatch_billing_import(dispatch_payload)
    except (QueueDispatchError, Exception) as exc:
        await set_tenant_context(session, tenant.organization_id)
        job.status = "failed"
        job.error_detail = f"Failed to enqueue ingestion job: {type(exc).__name__}"
        await session.commit()
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="QUEUE_UNAVAILABLE",
            message=(
                "Background queue temporarily unavailable; import marked failed for safe retry."
            ),
        ) from exc

    return _to_job_out(job)


async def list_jobs(
    session: AsyncSession, tenant: TenantContext, *, limit: int = 50, offset: int = 0
) -> ImportJobListResponse:
    rows, total = await repository.list_import_jobs(
        session, organization_id=tenant.organization_id, limit=limit, offset=offset
    )
    return ImportJobListResponse(
        items=[_to_job_out(job, raw) for job, raw in rows],
        total_count=total,
        limit=limit,
        offset=offset,
    )


async def get_job(session: AsyncSession, tenant: TenantContext, job_id: uuid.UUID) -> ImportJobOut:
    job = await repository.get_import_job(
        session, organization_id=tenant.organization_id, job_id=job_id
    )
    if job is None:
        raise NotFoundError("Billing import job not found")
    return _to_job_out(job)


async def get_freshness_summary(
    session: AsyncSession, tenant: TenantContext
) -> FreshnessSummaryResponse:
    jobs = await repository.get_active_freshness_rows(session, tenant.organization_id)
    if not jobs:
        return FreshnessSummaryResponse(providers=[], has_any_data=False, overall_warnings=[])

    by_provider: dict[str, list[BillingImportJob]] = {}
    for j in jobs:
        by_provider.setdefault(j.provider_key, []).append(j)

    items: list[ProviderFreshnessItem] = []
    overall_warnings: list[str] = []
    for prov, pjobs in sorted(by_provider.items()):
        latest_job = max(
            pjobs,
            key=lambda j: (j.billing_period_start, j.completed_at or j.created_at),
        )
        latest_start = max(j.billing_period_start for j in pjobs)
        latest_end = max(j.billing_period_end for j in pjobs)
        last_completed = max((j.completed_at for j in pjobs if j.completed_at), default=None)
        amort_set = sorted(
            {str(j.data_completeness_flags.get("amortization", "unknown")) for j in pjobs}
        )
        warnings_set: list[str] = []
        for j in pjobs:
            for w in j.data_completeness_flags.get("parity_warnings", []):
                if w not in warnings_set:
                    warnings_set.append(w)
                    if w not in overall_warnings:
                        overall_warnings.append(w)

        items.append(
            ProviderFreshnessItem(
                provider_key=prov,
                latest_job_id=latest_job.id,
                latest_period_start=latest_start,
                latest_period_end=latest_end,
                period_status=latest_job.period_status,
                last_completed_at=last_completed,
                active_snapshots_count=len(pjobs),
                rows_inserted=sum(j.rows_inserted for j in pjobs),
                total_billed_cost=sum((j.total_billed_cost for j in pjobs), Decimal("0")),
                total_effective_cost=sum((j.total_effective_cost for j in pjobs), Decimal("0")),
                reconciliation_delta=sum((j.reconciliation_delta for j in pjobs), Decimal("0")),
                data_completeness_flags=dict(latest_job.data_completeness_flags or {}),
                amortization_statuses=amort_set,
                parity_warnings=warnings_set,
            )
        )

    return FreshnessSummaryResponse(
        providers=items,
        has_any_data=True,
        overall_warnings=overall_warnings,
    )
