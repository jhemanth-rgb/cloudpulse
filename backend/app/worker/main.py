import uuid
from typing import Any

from arq.connections import RedisSettings

from app.core.config import get_settings
from app.core.database import check_database_ready, engine, worker_db_session
from app.core.logging import configure_logging, get_logger
from app.core.redis import close_redis_client
from app.modules.ingestion.pipeline import run_ingestion_job
from app.modules.ingestion.validator import UploadValidationError

logger = get_logger("cloudpulse.worker")


async def ping_task(ctx: dict[str, Any], message: str = "pong") -> dict[str, Any]:
    """Foundation background task verifying ARQ worker + DB reachability."""
    db_ok = await check_database_ready()
    logger.info("arq_ping_executed", message=message, postgres_ok=db_ok)
    return {"message": message, "postgres_ok": db_ok}


async def process_billing_import(
    ctx: dict[str, Any],
    organization_id_str: str,
    job_id_str: str,
    staging_key: str,
    original_filename: str,
    provider_hint: str = "auto",
    uploaded_by_str: str | None = None,
) -> dict[str, Any]:
    """Execute asynchronous billing ingestion job inside an RLS-scoped transaction."""
    org_id = uuid.UUID(organization_id_str)
    job_id = uuid.UUID(job_id_str)
    uploaded_by = uuid.UUID(uploaded_by_str) if uploaded_by_str else None

    async with worker_db_session() as session:
        try:
            job = await run_ingestion_job(
                session,
                organization_id=org_id,
                job_id=job_id,
                staging_key=staging_key,
                original_filename=original_filename,
                provider_hint=provider_hint,
                uploaded_by=uploaded_by,
            )
            return {
                "job_id": str(job.id),
                "status": job.status,
                "rows_inserted": job.rows_inserted,
            }
        except UploadValidationError as exc:
            # Validation errors are permanent; do not retry
            return {"job_id": str(job_id), "status": "failed", "error": exc.code}


async def on_startup(ctx: dict[str, Any]) -> None:
    configure_logging()
    logger.info("arq_worker_started")


async def on_shutdown(ctx: dict[str, Any]) -> None:
    await close_redis_client()
    await engine.dispose()
    logger.info("arq_worker_stopped")


class WorkerSettings:
    functions = [ping_task, process_billing_import]
    on_startup = on_startup
    on_shutdown = on_shutdown
    max_tries = 3
    job_timeout = get_settings().ingestion_timeout_seconds
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
