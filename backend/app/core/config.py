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

    # Redis
    redis_url: str = "redis://localhost:6379/0"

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

    # Object Storage (MinIO / S3-compatible)
    storage_backend: Literal["s3", "local"] = "s3"
    s3_endpoint_url: str = "http://localhost:9000"
    s3_public_endpoint_url: str = "http://localhost:9000"
    s3_addressing_style: Literal["auto", "path", "virtual"] = "path"
    s3_region: str = "us-east-1"
    s3_bucket: str = "cloudpulse-billing"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = Field(default="minioadmin123")
    local_storage_dir: str = Field(
        default_factory=lambda: str(Path(tempfile.gettempdir()) / "cloudpulse-storage")
    )

    # Ingestion Limits
    max_upload_bytes: int = 104_857_600
    max_uncompressed_bytes: int = 524_288_000
    max_rows_per_import: int = 5_000_000
    max_gzip_expansion_ratio: float = 25.0
    ingestion_timeout_seconds: int = 180

    # CORS
    cors_origins: list[str] = ["http://localhost:3000"]

    @model_validator(mode="after")
    def validate_non_local_production_security(self) -> "Settings":
        """Fail fast on startup if production/staging uses dev credentials or unsafe URLs."""
        try:
            decoded = base64.b64decode(self.master_kek_b64.encode("ascii"), validate=True)
        except (binascii.Error, UnicodeEncodeError) as exc:
            raise ValueError("MASTER_KEK_B64 must be valid base64") from exc
        if len(decoded) != 32:
            raise ValueError("MASTER_KEK_B64 must decode to exactly 32 bytes (256-bit AES key)")

        if self.environment not in {"staging", "production"}:
            return self

        if (
            self.jwt_secret_key in _INSECURE_DEV_SECRETS
            or "change-in-production" in self.jwt_secret_key.lower()
            or len(self.jwt_secret_key) < 32
        ):
            raise ValueError(
                "JWT_SECRET_KEY must be replaced with a >=32-char cryptographic secret in "
                f"{self.environment}"
            )
        if self.master_kek_b64 in _INSECURE_DEV_SECRETS:
            raise ValueError(f"MASTER_KEK_B64 cannot use the dev key in {self.environment}")

        for label, dsn in (
            ("DATABASE_URL", self.database_url),
            ("MIGRATION_DATABASE_URL", self.migration_database_url),
        ):
            if any(marker in dsn for marker in ("dev_app_change_me", "dev_owner_change_me")):
                raise ValueError(
                    f"{label} cannot use development credentials in {self.environment}"
                )
            if "localhost" in dsn or "127.0.0.1" in dsn:
                raise ValueError(f"{label} cannot target localhost in {self.environment}")

        if self.storage_backend != "s3":
            raise ValueError(f"STORAGE_BACKEND must be 's3' in {self.environment}")
        if (
            self.s3_access_key in _INSECURE_DEV_SECRETS
            or self.s3_secret_key in _INSECURE_DEV_SECRETS
        ):
            raise ValueError(f"S3 credentials cannot use MinIO dev defaults in {self.environment}")

        for origin in self.cors_origins:
            parsed = urlparse(origin)
            if origin.strip() == "*":
                raise ValueError(f"CORS wildcard '*' is forbidden in {self.environment}")
            if parsed.hostname in {"localhost", "127.0.0.1"}:
                raise ValueError(f"CORS origin '{origin}' cannot reference localhost")
            if self.environment == "production" and parsed.scheme != "https":
                raise ValueError(f"CORS origin '{origin}' must use https:// in production")

        pub_s3 = urlparse(self.s3_public_endpoint_url)
        if pub_s3.hostname in {"localhost", "127.0.0.1"}:
            raise ValueError("S3_PUBLIC_ENDPOINT_URL cannot target localhost")
        if self.environment == "production" and pub_s3.scheme != "https":
            raise ValueError("S3_PUBLIC_ENDPOINT_URL must use https:// in production")

        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
