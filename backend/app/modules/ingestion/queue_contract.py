"""Shared queue payload contract and execution boundary for ARQ and Vercel Queues."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.config import get_settings
from app.core.database import set_tenant_context, worker_db_session
from app.core.logging import get_logger
from app.core.storage import StorageBackend
from app.modules.audit import service as audit_service
from app.modules.ingestion import repository
from app.modules.ingestion.pipeline import run_ingestion_job
from app.modules.ingestion.sanitizer import sanitize_filename
from app.modules.ingestion.validator import UploadValidationError, detect_file_format_from_name

logger = get_logger("cloudpulse.ingestion.queue_contract")


class BillingImportDispatchPayload(BaseModel):
    """Strict, validated queue message schema shared across queue providers."""

    organization_id: uuid.UUID
    job_id: uuid.UUID
    staging_key: str = Field(min_length=1, max_length=512)
    original_filename: str = Field(min_length=1, max_length=255)
    provider_hint: Literal["auto", "aws", "azure", "gcp", "focus"] = "auto"
    uploaded_by: uuid.UUID | None = None

    @field_validator("original_filename")
    @classmethod
    def validate_safe_filename(cls, value: str) -> str:
        safe = sanitize_filename(value)
        try:
            detect_file_format_from_name(safe)
        except UploadValidationError as exc:
            raise ValueError(exc.message) from exc
        return safe

    @model_validator(mode="after")
    def validate_tenant_scoped_staging_key(self) -> BillingImportDispatchPayload:
        cleaned = self.staging_key.lstrip("/")
        parts = cleaned.split("/")
        expected_prefix = f"orgs/{self.organization_id}/staging/"
        if ".." in parts or not cleaned.startswith(expected_prefix):
            raise ValueError("staging_key must be scoped strictly to the tenant staging prefix")
        return self


class TransientIngestionExecutionError(RuntimeError):
    """Raised when an import job encounters a retryable failure before max_attempts."""


async def execute_billing_import_job(
    payload: BillingImportDispatchPayload,
    *,
    attempt: int = 1,
    max_attempts: int = 3,
    storage: StorageBackend | None = None,
) -> dict[str, Any]:
    """Execute validated ingestion work inside tenant-RLS scope across queue providers."""
    settings = get_settings()
    async with worker_db_session() as session:
        try:
            job = await asyncio.wait_for(
                run_ingestion_job(
                    session,
                    organization_id=payload.organization_id,
                    job_id=payload.job_id,
                    staging_key=payload.staging_key,
                    original_filename=payload.original_filename,
                    provider_hint=payload.provider_hint,
                    storage=storage,
                    uploaded_by=payload.uploaded_by,
                ),
                timeout=float(settings.ingestion_timeout_seconds),
            )
            return {
                "job_id": str(job.id),
                "status": job.status,
                "rows_inserted": job.rows_inserted,
            }
        except UploadValidationError as exc:
            # Permanent validation failure; never retry.
            return {"job_id": str(payload.job_id), "status": "failed", "error": exc.code}
        except ValueError as exc:
            # Missing job or org mismatch; permanent non-retryable boundary.
            logger.warning(
                "ingestion_job_terminal_boundary",
                job_id=str(payload.job_id),
                organization_id=str(payload.organization_id),
                reason=type(exc).__name__,
            )
            return {
                "job_id": str(payload.job_id),
                "status": "failed",
                "error": "JOB_NOT_FOUND_OR_UNAUTHORIZED",
            }
        except TimeoutError as exc:
            await session.rollback()
            await set_tenant_context(session, payload.organization_id)
            failed_job = await repository.get_import_job(
                session, organization_id=payload.organization_id, job_id=payload.job_id
            )
            exhausted = attempt >= max_attempts
            if failed_job is not None and failed_job.status not in {
                "completed",
                "duplicate_skipped",
            }:
                flags = dict(failed_job.data_completeness_flags or {})
                dispatch_meta = dict(flags.get("dispatch") or {})
                dispatch_meta["attempt_count"] = attempt
                dispatch_meta["max_attempts"] = max_attempts
                dispatch_meta["last_error"] = "TIMEOUT"
                dispatch_meta["dead_letter"] = exhausted
                dispatch_meta["retryable"] = True
                flags["dispatch"] = dispatch_meta
                failed_job.data_completeness_flags = flags
                failed_job.status = "failed"
                failed_job.error_detail = (
                    f"Ingestion execution timed out after {settings.ingestion_timeout_seconds}s"
                )
                failed_job.completed_at = datetime.now(UTC)
                if exhausted:
                    await audit_service.record_event(
                        session,
                        organization_id=payload.organization_id,
                        actor_user_id=payload.uploaded_by,
                        action="ingestion.dead_lettered",
                        resource_type="billing_import_job",
                        resource_id=str(payload.job_id),
                        details={
                            "attempt": attempt,
                            "max_attempts": max_attempts,
                            "error": "TIMEOUT",
                        },
                    )
                await session.commit()
            logger.warning(
                "ingestion_job_timeout",
                job_id=str(payload.job_id),
                attempt=attempt,
                max_attempts=max_attempts,
            )
            if not exhausted:
                raise TransientIngestionExecutionError("Ingestion execution timed out") from exc
            return {"job_id": str(payload.job_id), "status": "failed", "error": "TIMEOUT"}
        except Exception as exc:
            await session.rollback()
            await set_tenant_context(session, payload.organization_id)
            failed_job = await repository.get_import_job(
                session, organization_id=payload.organization_id, job_id=payload.job_id
            )
            exhausted = attempt >= max_attempts
            if failed_job is not None and failed_job.status not in {
                "completed",
                "duplicate_skipped",
            }:
                flags = dict(failed_job.data_completeness_flags or {})
                dispatch_meta = dict(flags.get("dispatch") or {})
                dispatch_meta["attempt_count"] = attempt
                dispatch_meta["max_attempts"] = max_attempts
                dispatch_meta["last_error"] = type(exc).__name__
                dispatch_meta["dead_letter"] = exhausted
                dispatch_meta["retryable"] = True
                flags["dispatch"] = dispatch_meta
                failed_job.data_completeness_flags = flags
                if exhausted:
                    failed_job.status = "failed"
                    failed_job.completed_at = datetime.now(UTC)
                    await audit_service.record_event(
                        session,
                        organization_id=payload.organization_id,
                        actor_user_id=payload.uploaded_by,
                        action="ingestion.dead_lettered",
                        resource_type="billing_import_job",
                        resource_id=str(payload.job_id),
                        details={
                            "attempt": attempt,
                            "max_attempts": max_attempts,
                            "error_type": type(exc).__name__,
                        },
                    )
                await session.commit()
            logger.warning(
                "ingestion_job_execution_error",
                job_id=str(payload.job_id),
                attempt=attempt,
                max_attempts=max_attempts,
                error_type=type(exc).__name__,
            )
            if not exhausted:
                raise TransientIngestionExecutionError(type(exc).__name__) from exc
            return {
                "job_id": str(payload.job_id),
                "status": "failed",
                "error": "MAX_ATTEMPTS_EXCEEDED",
            }
