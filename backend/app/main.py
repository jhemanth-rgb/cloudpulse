import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.database import engine
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.redis import close_redis_client, get_redis_client
from app.core.storage import get_storage_backend
from app.modules.analytics.router import router as analytics_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.connections.router import router as connections_router
from app.modules.demo.router import router as demo_router
from app.modules.forecasting.router import budgets_router, forecasting_router
from app.modules.health.router import router as health_router
from app.modules.ingestion.router import internal_router as internal_ingestion_router
from app.modules.ingestion.router import router as ingestion_router
from app.modules.intelligence.router import anomalies_router, waste_router
from app.modules.optimization.router import optimization_router, savings_ledger_router
from app.modules.organizations.router import router as organizations_router

logger = get_logger("cloudpulse.api")
_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    get_redis_client()
    try:
        get_storage_backend().ensure_bucket_exists()
    except Exception as exc:
        logger.warning("storage_bucket_init_deferred", error=str(exc))
    logger.info("cloudpulse_api_started")
    try:
        yield
    finally:
        await close_redis_client()
        await engine.dispose()
        logger.info("cloudpulse_api_stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    is_prod = settings.environment == "production"
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Organization-Id", "X-Request-Id"],
    )

    @app.middleware("http")
    async def request_context_and_security_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        raw_req_id = request.headers.get("X-Request-Id", "")
        req_id = raw_req_id if _SAFE_REQUEST_ID_RE.match(raw_req_id) else str(uuid.uuid4())
        request.state.request_id = req_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=req_id, path=request.url.path)

        content_len_hdr = request.headers.get("content-length")
        if content_len_hdr and content_len_hdr.isdigit():
            if int(content_len_hdr) > settings.max_api_json_body_bytes:
                return JSONResponse(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    content={
                        "error": {
                            "code": "PAYLOAD_TOO_LARGE",
                            "message": (
                                "API request body exceeds platform limit; use presigned upload."
                            ),
                            "request_id": req_id,
                            "details": {},
                        }
                    },
                )

        response = await call_next(request)
        response.headers["X-Request-Id"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if is_prod:
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains; preload"
            )
        return response

    register_exception_handlers(app)

    # Health & readiness probes at root
    app.include_router(health_router)

    # Versioned REST API (/api/v1)
    api_prefix = "/api/v1"
    app.include_router(auth_router, prefix=api_prefix)
    app.include_router(organizations_router, prefix=api_prefix)
    app.include_router(connections_router, prefix=api_prefix)
    app.include_router(audit_router, prefix=api_prefix)
    app.include_router(ingestion_router, prefix=api_prefix)
    app.include_router(internal_ingestion_router, prefix=api_prefix)
    app.include_router(analytics_router, prefix=api_prefix)
    app.include_router(anomalies_router, prefix=api_prefix)
    app.include_router(waste_router, prefix=api_prefix)
    app.include_router(forecasting_router, prefix=api_prefix)
    app.include_router(budgets_router, prefix=api_prefix)
    app.include_router(optimization_router, prefix=api_prefix)
    app.include_router(savings_ledger_router, prefix=api_prefix)
    app.include_router(demo_router, prefix=api_prefix)

    return app


app = create_app()
