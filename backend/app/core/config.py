import base64
import binascii
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_DEV_SECRETS = {
    "local-dev-jwt-secret-change-in-production-32chars-min",
    "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
    "dev_app_change_me",
    "dev_owner_change_me",
    "minioadmin",
    "minioadmin123",
}


class Settings(BaseSettings):
    """Centralized configuration for CLOUDPULSE backend and ARQ workers."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "CLOUDPULSE API"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "staging", "production"] = "development"
    log_level: str = "INFO"

    # Database: runtime uses least-privilege non-superuser role; migrations use owner role.
    database_url: str = (
        "postgresql+asyncpg://cloudpulse_app:dev_app_change_me@localhost:5432/cloudpulse"
    )
    migration_database_url: str = (
        "postgresql+asyncpg://cloudpulse_owner:dev_owner_change_me@localhost:5432/cloudpulse"
    )
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_use_null_pool: bool = False
    db_statement_cache_size: int | None = Field(default=None, ge=0)
    db_pool_recycle_seconds: int = Field(default=300, ge=30)

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    redis_health_check_interval: int | None = Field(default=None, ge=0, le=300)

    # Authentication (HS256 locked to prevent algorithm confusion / none-alg attacks)
    jwt_secret_key: str = Field(
        default="local-dev-jwt-secret-change-in-production-32chars-min",
        min_length=32,
    )
    jwt_algorithm: Literal["HS256"] = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    # Demo mode toggle (Step 7: keep disabled in production until all security gates pass)
    enable_public_demo: bool = True

    # Rate limits (per SECURITY_IMPLEMENTATION_PLAN.md)
    auth_rate_limit_per_minute: int = 10
    presign_rate_limit_per_hour: int = 20
    analytics_rate_limit_per_minute: int = 120
    demo_session_rate_limit_per_minute: int = 30
    max_api_json_body_bytes: int = 2_097_152

    # Envelope encryption master key (base64 32 bytes)
    master_kek_b64: str = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="

    # Object Storage (MinIO / S3-compatible locally or production S3/R2; Vercel Blob supported)
    storage_backend: Literal["s3", "local", "vercel_blob"] = "s3"
    s3_endpoint_url: str = "http://localhost:9000"
    s3_public_endpoint_url: str = "http://localhost:9000"
    s3_addressing_style: Literal["auto", "path", "virtual"] = "path"
    s3_region: str = "us-east-1"
    s3_bucket: str = "cloudpulse-billing"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = Field(default="minioadmin123")
    blob_read_write_token: str | None = Field(default=None)
    blob_store_id: str | None = None
    blob_access: Literal["private"] = "private"
    blob_timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    blob_max_retries: int = Field(default=2, ge=0, le=5)
    local_storage_dir: str = Field(
        default_factory=lambda: str(Path(tempfile.gettempdir()) / "cloudpulse-storage")
    )

    # Ingestion Limits
    max_upload_bytes: int = 104_857_600
    max_uncompressed_bytes: int = 524_288_000
    max_rows_per_import: int = 5_000_000
    max_gzip_expansion_ratio: float = 25.0
    ingestion_timeout_seconds: int = 180

    # Asynchronous Job Dispatch (arq locally, db_durable on Hobby serverless, vercel_queue on Pro)
    job_runner_mode: Literal["arq", "vercel_queue", "db_durable"] = "arq"
    vercel_queue_topic: str = "billing-imports"
    vercel_queue_max_attempts: int = 3
    vercel_queue_retry_after_seconds: int = 30
    internal_cron_secret: str | None = Field(default=None)
    cron_secret: str | None = Field(default=None)
    stale_ingestion_job_minutes: int = Field(default=15, ge=5, le=120)

    @property
    def accepted_cron_secrets(self) -> tuple[str, ...]:
        """Return configured cron bearer secrets (Vercel native CRON_SECRET + legacy alias)."""
        secrets_list: list[str] = []
        for raw in (self.cron_secret, self.internal_cron_secret):
            cleaned = (raw or "").strip()
            if cleaned and cleaned not in secrets_list:
                secrets_list.append(cleaned)
        return tuple(secrets_list)

    @property
    def effective_redis_health_check_interval(self) -> int:
        """Disable periodic idle Redis PINGs in serverless queue mode unless overridden."""
        if self.redis_health_check_interval is not None:
            return self.redis_health_check_interval
        return 0 if self.job_runner_mode in {"vercel_queue", "db_durable"} else 30

    # CORS & Trusted Proxy
    cors_origins: list[str] = ["http://localhost:3000"]
    trusted_proxy_hops: int = Field(default=1, ge=0, le=5)

    @model_validator(mode="after")
    def validate_non_local_production_security(self) -> "Settings":
        """Fail fast on startup if production/staging uses dev credentials or unsafe URLs."""
        try:
            decoded = base64.b64decode(self.master_kek_b64.encode("ascii"), validate=True)
        except (binascii.Error, UnicodeEncodeError) as exc:
            raise ValueError("MASTER_KEK_B64 must be valid base64") from exc
        if len(decoded) != 32:
            raise ValueError("MASTER_KEK_B64 must decode to exactly 32 bytes (256-bit AES key)")

        for env_label, raw_cron in (
            ("CRON_SECRET", self.cron_secret),
            ("INTERNAL_CRON_SECRET", self.internal_cron_secret),
        ):
            if raw_cron is not None:
                cleaned_cron = raw_cron.strip()
                if not cleaned_cron or "REPLACE_" in cleaned_cron or len(cleaned_cron) < 32:
                    raise ValueError(
                        f"{env_label} must be a >=32-char non-placeholder secret when set"
                    )

        if self.environment not in {"staging", "production"}:
            return self

        if (
            self.jwt_secret_key in _INSECURE_DEV_SECRETS
            or "change-in-production" in self.jwt_secret_key.lower()
            or "REPLACE_" in self.jwt_secret_key
            or len(self.jwt_secret_key) < 32
        ):
            raise ValueError(
                "JWT_SECRET_KEY must be replaced with a >=32-char cryptographic secret in "
                f"{self.environment}"
            )
        if self.master_kek_b64 in _INSECURE_DEV_SECRETS or "REPLACE_" in self.master_kek_b64:
            raise ValueError(f"MASTER_KEK_B64 cannot use the dev key in {self.environment}")

        _local_hosts = {"localhost", "127.0.0.1", "::1", "postgres", "redis", ""}
        _owner_roles = {
            "neondb_owner",
            "cloudpulse_owner",
            "postgres",
            "cloud_admin",
            "neon_superuser",
        }
        for label, dsn in (
            ("DATABASE_URL", self.database_url),
            ("MIGRATION_DATABASE_URL", self.migration_database_url),
        ):
            if any(
                marker in dsn for marker in ("dev_app_change_me", "dev_owner_change_me", "REPLACE_")
            ):
                raise ValueError(
                    f"{label} cannot use development credentials in {self.environment}"
                )
            parsed_db = urlparse(dsn)
            if (parsed_db.hostname or "").lower() in _local_hosts:
                raise ValueError(f"{label} cannot target localhost in {self.environment}")

        runtime_db = urlparse(self.database_url)
        mig_db = urlparse(self.migration_database_url)
        runtime_user = (runtime_db.username or "").strip()
        mig_user = (mig_db.username or "").strip()
        if not runtime_user or runtime_user.lower() in _owner_roles or runtime_user == mig_user:
            raise ValueError(
                "DATABASE_URL must use a least-privilege non-owner runtime role "
                f"(never an owner/migration role) in {self.environment}"
            )

        mig_host = (mig_db.hostname or "").lower()
        if "-pooler" in mig_host:
            raise ValueError(
                "MIGRATION_DATABASE_URL must target a direct non-pooled PostgreSQL endpoint "
                "(without '-pooler') so Alembic and role DDL run safely outside PgBouncer"
            )

        if "REPLACE_" in self.redis_url:
            raise ValueError(f"REDIS_URL cannot use a placeholder value in {self.environment}")
        parsed_redis = urlparse(self.redis_url)
        if parsed_redis.scheme.lower() != "rediss":
            raise ValueError(f"REDIS_URL must use TLS ('rediss://') in {self.environment}")
        if (parsed_redis.hostname or "").lower() in _local_hosts:
            raise ValueError(f"REDIS_URL cannot target localhost in {self.environment}")
        if not parsed_redis.password:
            raise ValueError(f"REDIS_URL must include credentials in {self.environment}")

        if self.storage_backend == "local":
            raise ValueError(f"STORAGE_BACKEND='local' is forbidden in {self.environment}")

        if self.storage_backend == "s3":
            if (
                self.s3_access_key in _INSECURE_DEV_SECRETS
                or self.s3_secret_key in _INSECURE_DEV_SECRETS
            ):
                raise ValueError(
                    f"S3 credentials cannot use MinIO dev defaults in {self.environment}"
                )
            pub_s3 = urlparse(self.s3_public_endpoint_url)
            if pub_s3.hostname in {"localhost", "127.0.0.1"}:
                raise ValueError("S3_PUBLIC_ENDPOINT_URL cannot target localhost")
            if self.environment == "production" and pub_s3.scheme != "https":
                raise ValueError("S3_PUBLIC_ENDPOINT_URL must use https:// in production")
        elif self.storage_backend == "vercel_blob":
            if self.blob_access != "private":
                raise ValueError("BLOB_ACCESS must remain 'private' in non-local environments")
            token = (self.blob_read_write_token or "").strip()
            store_id = (self.blob_store_id or "").strip()
            if not token and not store_id:
                raise ValueError(
                    "STORAGE_BACKEND='vercel_blob' requires BLOB_READ_WRITE_TOKEN or BLOB_STORE_ID"
                )
            if token and ("REPLACE_" in token or not token.startswith("vercel_blob_rw_")):
                raise ValueError("BLOB_READ_WRITE_TOKEN appears to be invalid or a placeholder")

        if not self.cors_origins:
            raise ValueError(f"CORS_ORIGINS cannot be empty in {self.environment}")
        for origin in self.cors_origins:
            parsed = urlparse(origin)
            if origin.strip() == "*":
                raise ValueError(f"CORS wildcard '*' is forbidden in {self.environment}")
            if parsed.hostname in {"localhost", "127.0.0.1"}:
                raise ValueError(f"CORS origin '{origin}' cannot reference localhost")
            if parsed.scheme != "https":
                raise ValueError(f"CORS origin '{origin}' must use https:// in {self.environment}")

        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
