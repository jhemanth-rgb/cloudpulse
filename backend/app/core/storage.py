import shutil
import uuid
from pathlib import Path
from typing import Any, Protocol

import boto3
from botocore.client import Config as BotoConfig
from botocore.exceptions import ClientError

from app.core.config import get_settings


class ObjectNotFoundError(Exception):
    """Raised when an expected object does not exist in storage."""


class StorageBackend(Protocol):
    """Abstract storage interface isolating MinIO/S3/R2 and local filesystem."""

    def build_staging_key(
        self, organization_id: uuid.UUID, upload_id: uuid.UUID, filename: str
    ) -> str: ...

    def build_raw_key(
        self, organization_id: uuid.UUID, job_id: uuid.UUID, filename: str
    ) -> str: ...

    def build_canonical_parquet_key(
        self,
        organization_id: uuid.UUID,
        provider_key: str,
        billing_period: str,
        job_id: uuid.UUID,
    ) -> str: ...

    def generate_presigned_put_url(
        self, key: str, *, content_type: str, expires_seconds: int = 300
    ) -> str: ...

    def generate_presigned_get_url(self, key: str, *, expires_seconds: int = 300) -> str: ...

    def head_object(self, key: str) -> int: ...

    def download_to_path(self, key: str, dest_path: Path) -> None: ...

    def upload_from_path(
        self, src_path: Path, key: str, *, content_type: str = "application/octet-stream"
    ) -> str: ...

    def copy_object(self, src_key: str, dest_key: str) -> str: ...

    def delete_object(self, key: str) -> None: ...

    def check_ready(self) -> bool: ...

    def ensure_bucket_exists(self) -> None: ...


def _validate_org_key(key: str) -> str:
    cleaned = key.lstrip("/")
    if ".." in cleaned.split("/") or not cleaned.startswith("orgs/"):
        raise ValueError(f"Invalid tenant-scoped storage key: {key}")
    return cleaned


class S3StorageBackend:
    """S3-compatible object storage backed by MinIO locally or S3/R2 in production."""

    def __init__(self) -> None:
        settings = get_settings()
        self.bucket = settings.s3_bucket
        boto_cfg = BotoConfig(
            signature_version="s3v4",
            s3={"addressing_style": settings.s3_addressing_style},
        )
        self._internal = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=boto_cfg,
        )
        self._public = boto3.client(
            "s3",
            endpoint_url=settings.s3_public_endpoint_url,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=boto_cfg,
        )

    def build_staging_key(
        self, organization_id: uuid.UUID, upload_id: uuid.UUID, filename: str
    ) -> str:
        return f"orgs/{organization_id}/staging/{upload_id}/{filename}"

    def build_raw_key(self, organization_id: uuid.UUID, job_id: uuid.UUID, filename: str) -> str:
        return f"orgs/{organization_id}/raw/{job_id}/{filename}"

    def build_canonical_parquet_key(
        self,
        organization_id: uuid.UUID,
        provider_key: str,
        billing_period: str,
        job_id: uuid.UUID,
    ) -> str:
        return (
            f"orgs/{organization_id}/canonical/provider={provider_key}/"
            f"billing_period={billing_period}/job-{job_id}.parquet"
        )

    def generate_presigned_put_url(
        self, key: str, *, content_type: str, expires_seconds: int = 300
    ) -> str:
        safe_key = _validate_org_key(key)
        url: str = self._public.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": safe_key, "ContentType": content_type},
            ExpiresIn=expires_seconds,
        )
        return url

    def generate_presigned_get_url(self, key: str, *, expires_seconds: int = 300) -> str:
        safe_key = _validate_org_key(key)
        url: str = self._public.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": safe_key},
            ExpiresIn=expires_seconds,
        )
        return url

    def head_object(self, key: str) -> int:
        safe_key = _validate_org_key(key)
        try:
            resp: dict[str, Any] = self._internal.head_object(Bucket=self.bucket, Key=safe_key)
            return int(resp["ContentLength"])
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in {"404", "NoSuchKey", "NotFound"}:
                raise ObjectNotFoundError(f"Object not found: {safe_key}") from exc
            raise

    def download_to_path(self, key: str, dest_path: Path) -> None:
        safe_key = _validate_org_key(key)
        try:
            self._internal.download_file(self.bucket, safe_key, str(dest_path))
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in {"404", "NoSuchKey", "NotFound"}:
                raise ObjectNotFoundError(f"Object not found: {safe_key}") from exc
            raise

    def upload_from_path(
        self, src_path: Path, key: str, *, content_type: str = "application/octet-stream"
    ) -> str:
        safe_key = _validate_org_key(key)
        self._internal.upload_file(
            str(src_path),
            self.bucket,
            safe_key,
            ExtraArgs={"ContentType": content_type},
        )
        return f"s3://{self.bucket}/{safe_key}"

    def copy_object(self, src_key: str, dest_key: str) -> str:
        safe_src = _validate_org_key(src_key)
        safe_dest = _validate_org_key(dest_key)
        self._internal.copy_object(
            Bucket=self.bucket,
            CopySource={"Bucket": self.bucket, "Key": safe_src},
            Key=safe_dest,
        )
        return f"s3://{self.bucket}/{safe_dest}"

    def delete_object(self, key: str) -> None:
        safe_key = _validate_org_key(key)
        self._internal.delete_object(Bucket=self.bucket, Key=safe_key)

    def ensure_bucket_exists(self) -> None:
        try:
            self._internal.head_bucket(Bucket=self.bucket)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in {"404", "NoSuchBucket", "NotFound"}:
                self._internal.create_bucket(Bucket=self.bucket)
            else:
                raise

    def check_ready(self) -> bool:
        self.ensure_bucket_exists()
        return True


class LocalFilesystemStorageBackend:
    """Deterministic local filesystem storage backend for isolated unit testing."""

    def __init__(self, base_dir: Path | None = None) -> None:
        settings = get_settings()
        self.base_dir = base_dir or Path(settings.local_storage_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        safe_key = _validate_org_key(key)
        target = (self.base_dir / safe_key).resolve()
        if not str(target).startswith(str(self.base_dir.resolve())):
            raise ValueError("Path traversal blocked")
        return target

    def build_staging_key(
        self, organization_id: uuid.UUID, upload_id: uuid.UUID, filename: str
    ) -> str:
        return f"orgs/{organization_id}/staging/{upload_id}/{filename}"

    def build_raw_key(self, organization_id: uuid.UUID, job_id: uuid.UUID, filename: str) -> str:
        return f"orgs/{organization_id}/raw/{job_id}/{filename}"

    def build_canonical_parquet_key(
        self,
        organization_id: uuid.UUID,
        provider_key: str,
        billing_period: str,
        job_id: uuid.UUID,
    ) -> str:
        return (
            f"orgs/{organization_id}/canonical/provider={provider_key}/"
            f"billing_period={billing_period}/job-{job_id}.parquet"
        )

    def generate_presigned_put_url(
        self, key: str, *, content_type: str, expires_seconds: int = 300
    ) -> str:
        safe_key = _validate_org_key(key)
        return f"local://{safe_key}"

    def generate_presigned_get_url(self, key: str, *, expires_seconds: int = 300) -> str:
        safe_key = _validate_org_key(key)
        return f"local://{safe_key}"

    def head_object(self, key: str) -> int:
        path = self._resolve(key)
        if not path.is_file():
            raise ObjectNotFoundError(f"Object not found: {key}")
        return path.stat().st_size

    def download_to_path(self, key: str, dest_path: Path) -> None:
        src = self._resolve(key)
        if not src.is_file():
            raise ObjectNotFoundError(f"Object not found: {key}")
        shutil.copyfile(src, dest_path)

    def upload_from_path(
        self, src_path: Path, key: str, *, content_type: str = "application/octet-stream"
    ) -> str:
        dest = self._resolve(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src_path, dest)
        return f"local://{_validate_org_key(key)}"

    def copy_object(self, src_key: str, dest_key: str) -> str:
        src = self._resolve(src_key)
        if not src.is_file():
            raise ObjectNotFoundError(f"Object not found: {src_key}")
        dest = self._resolve(dest_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        return f"local://{_validate_org_key(dest_key)}"

    def delete_object(self, key: str) -> None:
        target = self._resolve(key)
        if target.exists():
            target.unlink()

    def ensure_bucket_exists(self) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def check_ready(self) -> bool:
        return self.base_dir.exists()


def get_storage_backend() -> StorageBackend:
    """Return configured Object Storage backend."""
    settings = get_settings()
    if settings.storage_backend == "local":
        return LocalFilesystemStorageBackend()
    return S3StorageBackend()
