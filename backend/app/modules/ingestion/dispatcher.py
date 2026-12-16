"""Provider-independent asynchronous job dispatcher supporting ARQ and Vercel Queues."""

from __future__ import annotations

import asyncio
from typing import Protocol

from arq.connections import RedisSettings, create_pool
from vercel.queue import DuplicateIdempotencyKeyError, QueueError
from vercel.queue import send as vercel_queue_send

from app.core.config import get_settings
from app.core.logging import get_logger
from app.modules.ingestion.queue_contract import (
    BillingImportDispatchPayload,
    TransientIngestionExecutionError,
    execute_billing_import_job,
)

logger = get_logger("cloudpulse.ingestion.dispatcher")


class QueueDispatchError(RuntimeError):
    """Raised when an asynchronous job dispatcher cannot enqueue work."""


class IngestionDispatcher(Protocol):
    """Abstract queue dispatcher for background billing ingestion jobs."""

    async def dispatch_billing_import(self, payload: BillingImportDispatchPayload) -> str | None:
        """Validate and enqueue a billing import job idempotently."""
        ...


class ArqIngestionDispatcher:
    """Default local/container dispatcher backed by Redis + ARQ."""

    async def dispatch_billing_import(self, payload: BillingImportDispatchPayload) -> str | None:
        settings = get_settings()
        arq_pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        try:
            job = await arq_pool.enqueue_job(
                "process_billing_import",
                str(payload.organization_id),
                str(payload.job_id),
                payload.staging_key,
                payload.original_filename,
                payload.provider_hint,
                str(payload.uploaded_by) if payload.uploaded_by else None,
                _job_id=f"billing-import:{payload.job_id}",
            )
            return str(job.job_id) if job is not None else f"billing-import:{payload.job_id}"
        except Exception as exc:
            logger.warning(
                "arq_dispatch_failed",
                job_id=str(payload.job_id),
                error_type=type(exc).__name__,
            )
            raise QueueDispatchError("ARQ queue dispatch unavailable") from exc
        finally:
            close_fn = getattr(arq_pool, "aclose", None) or getattr(arq_pool, "close", None)
            if close_fn is not None:
                await close_fn()


class VercelQueueIngestionDispatcher:
    """Serverless push-queue dispatcher backed by Vercel Queues."""

    async def dispatch_billing_import(self, payload: BillingImportDispatchPayload) -> str | None:
        settings = get_settings()
        idempotency_key = f"billing-import:{payload.job_id}"
        body = payload.model_dump(mode="json")
        try:
            msg_id = await vercel_queue_send(
                settings.vercel_queue_topic,
                body,
                idempotency_key=idempotency_key,
                headers={"x-organization-id": str(payload.organization_id)},
            )
            return str(msg_id) if msg_id is not None else idempotency_key
        except DuplicateIdempotencyKeyError:
            logger.info(
                "vercel_queue_duplicate_idempotent_drop",
                job_id=str(payload.job_id),
                topic=settings.vercel_queue_topic,
            )
            return idempotency_key
        except (QueueError, Exception) as exc:
            logger.warning(
                "vercel_queue_dispatch_failed",
                job_id=str(payload.job_id),
                topic=settings.vercel_queue_topic,
                error_type=type(exc).__name__,
            )
            raise QueueDispatchError("Vercel queue dispatch unavailable") from exc


class DbDurableIngestionDispatcher:
    """Serverless-safe PostgreSQL-backed durable dispatcher with bounded retries.

    Designed for Vercel Hobby environments where dedicated queue push subscribers
    are unavailable, while preserving PostgreSQL durable job state, atomic claim
    locking, retry tracking, dead-letter status, and Upstash zero-polling guarantees.
    """

    async def dispatch_billing_import(self, payload: BillingImportDispatchPayload) -> str | None:
        settings = get_settings()
        max_attempts = max(1, settings.vercel_queue_max_attempts)
        for attempt in range(1, max_attempts + 1):
            try:
                result = await execute_billing_import_job(
                    payload,
                    attempt=attempt,
                    max_attempts=max_attempts,
                )
                logger.info(
                    "db_durable_job_finished",
                    job_id=str(payload.job_id),
                    attempt=attempt,
                    status=result.get("status"),
                )
                return f"db-durable:{payload.job_id}"
            except TransientIngestionExecutionError:
                if attempt >= max_attempts:
                    return f"db-durable:{payload.job_id}"
                delay = min(2.0, 0.25 * (2 ** (attempt - 1)))
                await asyncio.sleep(delay)
        return f"db-durable:{payload.job_id}"


def get_ingestion_dispatcher() -> IngestionDispatcher:
    """Resolve the active job dispatcher from JOB_RUNNER_MODE configuration."""
    mode = get_settings().job_runner_mode
    if mode == "arq":
        return ArqIngestionDispatcher()
    if mode == "db_durable":
        return DbDurableIngestionDispatcher()
    if mode == "vercel_queue":
        return VercelQueueIngestionDispatcher()
    raise ValueError(f"Unsupported JOB_RUNNER_MODE: {mode!r}")
