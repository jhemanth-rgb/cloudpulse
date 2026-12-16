"""Vercel Queues push-consumer entrypoint sharing ingestion business logic."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError
from vercel.queue import Message, RetryAfter, subscribe

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.modules.ingestion.queue_contract import (
    BillingImportDispatchPayload,
    TransientIngestionExecutionError,
    execute_billing_import_job,
)

logger = get_logger("cloudpulse.worker.vercel_queue")
_settings = get_settings()


@subscribe(
    topic=_settings.vercel_queue_topic,
    retry_after=_settings.vercel_queue_retry_after_seconds,
    max_attempts=_settings.vercel_queue_max_attempts,
)
async def handle_vercel_billing_import(message: Message[dict[str, Any]]) -> None:
    """Validate and execute a Vercel Queue billing import delivery idempotently."""
    configure_logging()
    settings = get_settings()
    delivery_count = max(1, int(message.metadata.delivery_count))
    max_attempts = max(1, settings.vercel_queue_max_attempts)

    try:
        payload = BillingImportDispatchPayload.model_validate(message.payload)
    except ValidationError as exc:
        # Invalid or tampered payloads are rejected permanently rather than retried.
        logger.warning(
            "vercel_queue_invalid_payload_dropped",
            message_id=str(message.message_id),
            delivery_count=delivery_count,
            error_count=len(exc.errors()),
        )
        return

    try:
        result = await execute_billing_import_job(
            payload,
            attempt=delivery_count,
            max_attempts=max_attempts,
        )
        logger.info(
            "vercel_queue_job_processed",
            message_id=str(message.message_id),
            job_id=str(payload.job_id),
            organization_id=str(payload.organization_id),
            status=result.get("status"),
            delivery_count=delivery_count,
        )
    except TransientIngestionExecutionError as exc:
        if delivery_count < max_attempts:
            backoff = min(300, settings.vercel_queue_retry_after_seconds * delivery_count)
            logger.warning(
                "vercel_queue_job_retry_scheduled",
                message_id=str(message.message_id),
                job_id=str(payload.job_id),
                delivery_count=delivery_count,
                retry_after_seconds=backoff,
            )
            raise RetryAfter(delay=backoff, reason="transient_ingestion_error") from exc
        raise
