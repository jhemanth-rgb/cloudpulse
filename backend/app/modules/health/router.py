from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.database import check_database_ready
from app.core.redis import check_redis_ready
from app.core.storage import get_storage_backend

router = APIRouter(tags=["Health"])


@router.get("/health")
@router.get("/api/v1/health")
async def liveness() -> dict[str, str]:
    """Basic process liveness probe."""
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.environment,
    }


@router.get("/ready")
@router.get("/api/v1/health/ready")
async def readiness() -> JSONResponse:
    """Dependency readiness probe checking PostgreSQL and Redis."""
    db_ok = False
    redis_ok = False
    storage_ok = False
    try:
        db_ok = await check_database_ready()
    except Exception:
        db_ok = False

    try:
        redis_ok = await check_redis_ready()
    except Exception:
        redis_ok = False

    try:
        storage_ok = get_storage_backend().check_ready()
    except Exception:
        storage_ok = False

    overall_ok = db_ok and redis_ok and storage_ok
    return JSONResponse(
        status_code=status.HTTP_200_OK if overall_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "status": "ready" if overall_ok else "degraded",
            "checks": {
                "postgres": "ok" if db_ok else "unreachable",
                "redis": "ok" if redis_ok else "unreachable",
                "storage": "ok" if storage_ok else "unreachable",
            },
        },
    )
