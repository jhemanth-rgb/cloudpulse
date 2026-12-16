import os
import shutil
import tempfile
import time
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, BinaryIO, Literal, Protocol, TypeVar

import boto3
import httpx2
from botocore.client import Config as BotoConfig
from botocore.exceptions import ClientError
from vercel.api import session as vercel_session
from vercel.blob import sync as blob_sync
from vercel.blob.errors import (
    BlobCredentialsError,
    BlobError,
    BlobNotFoundError,
    BlobServiceNotAvailable,
    BlobServiceRateLimited,
    BlobStreamError,
)
from vercel.blob.models import BlobCredentials, CredentialKind
from vercel.blob.sync import SyncBlobServiceOptions

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("cloudpulse.storage")
_T = TypeVar("_T")


class ObjectNotFoundError(Exception):
    """Raised when an expected object does not exist in storage."""


class StorageOperationNotSupportedError(NotImplementedError):
    """Raised when a backend cannot safely support an operation (e.g. private Blob presign)."""


class StorageProviderError(RuntimeError):
    """Raised when an upstream object storage provider fails, times out, or rejects auth."""


class StorageTimeoutError(StorageProviderError):
    """Raised when an object storage operation exceeds its configured timeout budget."""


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


def validate_org_key(key: str, *, expected_organization_id: uuid.UUID | None = None) -> str:
    """Validate strict tenant-scoped object key without traversal or control characters."""
    if "\\" in key or any(ord(ch) < 32 or ord(ch) == 127 for ch in key):
        raise ValueError("Invalid control characters or backslashes in storage key")
    cleaned = key.lstrip("/")
    parts = cleaned.split("/")
    if len(parts) < 3 or parts[0] != "orgs" or any(seg in {"", ".", ".."} for seg in parts):
        raise ValueError(f"Invalid tenant-scoped storage key: {key}")
    try:
        key_org_id = uuid.UUID(parts[1])
    except ValueError as exc:
        raise ValueError(f"Storage key missing valid organization UUID: {key}") from exc
    if expected_organization_id is not None and key_org_id != expected_organization_id:
        raise ValueError("Cross-tenant storage key access denied")
    return cleaned


_validate_org_key = validate_org_key


class _TenantKeyMixin:
    """Shared deterministic key builders across all StorageBackend providers."""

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


class S3StorageBackend(_TenantKeyMixin):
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


class LocalFilesystemStorageBackend(_TenantKeyMixin):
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


def _validate_placeholder_removed(token: str | None) -> str | None:
    if not token:
        return None
    cleaned = token.strip()
    if not cleaned:
        return None
    if "REPLACE_" in cleaned:
        raise StorageProviderError("Vercel Blob token cannot use a placeholder value")
    return cleaned


def _extract_store_id_from_rw_token(token: str) -> str:
    prefix = "vercel_blob_rw_"
    if not token.startswith(prefix):
        raise BlobCredentialsError("Blob read-write token has an invalid format")
    raw_store, separator, secret = token[len(prefix) :].partition("_")
    cleaned_store = raw_store.removeprefix("store_").strip()
    if not separator or not cleaned_store or not secret.strip().strip("_"):
        raise BlobCredentialsError("Blob read-write token has an invalid format")
    return cleaned_store


def _is_timeout_exception(exc: BaseException) -> bool:
    """Detect timeouts directly or wrapped inside Vercel Blob SDK exceptions."""
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if isinstance(cur, (TimeoutError, httpx2.TimeoutException)):
            return True
        cur = cur.__cause__ or cur.__context__
    return False


class _DeadlineBinaryReader:
    """Enforce a monotonic wall-clock timeout while reading upload payload chunks."""

    def __init__(self, inner: BinaryIO, *, deadline: float, timeout_seconds: float) -> None:
        self._inner = inner
        self._deadline = deadline
        self._timeout_seconds = timeout_seconds

    def read(self, size: int = -1) -> bytes:
        if time.monotonic() > self._deadline:
            raise TimeoutError(f"Vercel Blob upload exceeded {self._timeout_seconds}s timeout")
        return self._inner.read(size)


class VercelBlobStorageBackend(_TenantKeyMixin):
    """Private Vercel Blob object storage backend using server-side credentials only."""

    _HEALTHCHECK_SENTINEL = f"orgs/{uuid.UUID(int=0)}/.healthcheck"

    def __init__(self) -> None:
        settings = get_settings()
        if settings.blob_access != "private":
            raise ValueError("VercelBlobStorageBackend enforces access='private'")
        self._access: Literal["private"] = settings.blob_access
        self._timeout_seconds = settings.blob_timeout_seconds
        self._max_retries = settings.blob_max_retries
        self._token = _validate_placeholder_removed(settings.blob_read_write_token)
        self._store_id = _validate_placeholder_removed(settings.blob_store_id)

    def _credentials_factory(self) -> BlobCredentials:
        """Resolve server-side Vercel Blob credentials without mutating os.environ."""
        if self._token:
            embedded_store = _extract_store_id_from_rw_token(self._token)
            if self._store_id:
                expected_store = self._store_id.removeprefix("store_").strip()
                if expected_store and expected_store != embedded_store:
                    raise BlobCredentialsError(
                        "Configured BLOB_STORE_ID does not match BLOB_READ_WRITE_TOKEN"
                    )
            return BlobCredentials(self._token, embedded_store, CredentialKind.READ_WRITE)

        oidc_token: str | None = None
        try:
            from vercel.oidc import VercelOidcTokenError, get_vercel_oidc_token_sync

            try:
                oidc_token = get_vercel_oidc_token_sync()
            except VercelOidcTokenError:
                oidc_token = None
        except ImportError:
            oidc_token = None

        raw_store = (self._store_id or os.environ.get("BLOB_STORE_ID") or "").strip()
        cleaned_store = raw_store.removeprefix("store_").strip()
        if cleaned_store and oidc_token:
            return BlobCredentials(oidc_token, cleaned_store, CredentialKind.OIDC)

        env_token = (
            os.environ.get("BLOB_READ_WRITE_TOKEN")
            or os.environ.get("VERCEL_BLOB_READ_WRITE_TOKEN")
            or ""
        ).strip()
        if env_token:
            return BlobCredentials(
                env_token,
                _extract_store_id_from_rw_token(env_token),
                CredentialKind.READ_WRITE,
            )

        raise BlobCredentialsError(
            "Vercel Blob credentials missing (BLOB_READ_WRITE_TOKEN or OIDC + BLOB_STORE_ID)"
        )

    def _build_httpx_client(self, *, timeout_seconds: float | None = None) -> httpx2.Client:
        effective_timeout = self._timeout_seconds if timeout_seconds is None else timeout_seconds
        return httpx2.Client(
            timeout=httpx2.Timeout(effective_timeout),
            follow_redirects=False,
        )

    def _blob_session(self, *, timeout_seconds: float | None = None) -> AbstractContextManager[Any]:
        return vercel_session(
            service_options=[SyncBlobServiceOptions(credentials_factory=self._credentials_factory)],
            httpx_client_factory=lambda: self._build_httpx_client(timeout_seconds=timeout_seconds),
        )

    def _cleanup_aborted_upload(self, safe_key: str) -> None:
        """Best-effort delete when a staging upload times out or cancels mid-flight."""
        try:
            with self._blob_session(timeout_seconds=min(self._timeout_seconds, 5.0)):
                blob_sync.delete_blob(safe_key)
        except Exception as exc:
            logger.warning(
                "vercel_blob_aborted_upload_cleanup_skipped",
                error_type=type(exc).__name__,
            )

    def _run_with_retries(self, operation: str, fn: Callable[[], _T]) -> _T:
        attempts = self._max_retries + 1
        for attempt in range(attempts):
            try:
                return fn()
            except BlobNotFoundError as exc:
                raise ObjectNotFoundError(f"Object not found during {operation}") from exc
            except (
                BlobServiceRateLimited,
                BlobServiceNotAvailable,
                BlobStreamError,
                TimeoutError,
                httpx2.TimeoutException,
                BlobError,
            ) as exc:
                if _is_timeout_exception(exc):
                    logger.warning(
                        "vercel_blob_timeout",
                        operation=operation,
                        attempt=attempt + 1,
                        max_attempts=attempts,
                        timeout_seconds=self._timeout_seconds,
                        error_type=type(exc).__name__,
                    )
                    if attempt + 1 >= attempts:
                        raise StorageTimeoutError(
                            f"Vercel Blob {operation} timed out after {self._timeout_seconds}s"
                        ) from exc
                    delay = min(0.1 * (attempt + 1), self._timeout_seconds, 2.0)
                    time.sleep(delay)
                    continue

                if isinstance(
                    exc,
                    (BlobServiceRateLimited, BlobServiceNotAvailable, BlobStreamError),
                ):
                    logger.warning(
                        "vercel_blob_transient_error",
                        operation=operation,
                        attempt=attempt + 1,
                        max_attempts=attempts,
                        error_type=type(exc).__name__,
                    )
                    if attempt + 1 >= attempts:
                        raise StorageProviderError(
                            f"Vercel Blob {operation} failed after retries ({type(exc).__name__})"
                        ) from exc
                    retry_after = getattr(exc, "retry_after", None)
                    delay = min(
                        max(float(retry_after or 0), 0.1 * (attempt + 1)),
                        self._timeout_seconds,
                        2.0,
                    )
                    time.sleep(delay)
                    continue

                logger.warning(
                    "vercel_blob_provider_error",
                    operation=operation,
                    error_type=type(exc).__name__,
                )
                raise StorageProviderError(
                    f"Vercel Blob {operation} failed ({type(exc).__name__})"
                ) from exc
        raise StorageProviderError(f"Vercel Blob {operation} exhausted attempts")

    def generate_presigned_put_url(
        self, key: str, *, content_type: str, expires_seconds: int = 300
    ) -> str:
        _validate_org_key(key)
        raise StorageOperationNotSupportedError(
            "Vercel Blob Python SDK cannot generate unauthenticated presigned PUT URLs for "
            "private stores without exposing BLOB_READ_WRITE_TOKEN."
        )

    def generate_presigned_get_url(self, key: str, *, expires_seconds: int = 300) -> str:
        _validate_org_key(key)
        raise StorageOperationNotSupportedError(
            "Private Vercel Blob objects require authenticated server-side streaming downloads."
        )

    def head_object(self, key: str) -> int:
        safe_key = _validate_org_key(key)

        def _head() -> Any:
            with self._blob_session():
                return blob_sync.head_blob(safe_key)

        meta = self._run_with_retries("head_object", _head)
        return int(meta.size)

    def download_to_path(self, key: str, dest_path: Path) -> None:
        safe_key = _validate_org_key(key)
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        def _stream_download() -> None:
            fd, tmp_name = tempfile.mkstemp(
                prefix=".vblob_", suffix=".part", dir=str(dest_path.parent)
            )
            tmp_path = Path(tmp_name)
            deadline = time.monotonic() + self._timeout_seconds
            try:
                with os.fdopen(fd, "wb") as out_fh:
                    with self._blob_session():
                        with blob_sync.stream_blob(safe_key, access=self._access) as stream:
                            for chunk in stream:
                                if time.monotonic() > deadline:
                                    msg = (
                                        "Vercel Blob download exceeded "
                                        f"{self._timeout_seconds}s timeout"
                                    )
                                    raise TimeoutError(msg)
                                out_fh.write(chunk)
                os.replace(tmp_path, dest_path)
            except BaseException:
                tmp_path.unlink(missing_ok=True)
                raise

        self._run_with_retries("download_to_path", _stream_download)

    def upload_from_path(
        self, src_path: Path, key: str, *, content_type: str = "application/octet-stream"
    ) -> str:
        safe_key = _validate_org_key(key)
        if not src_path.is_file():
            raise ObjectNotFoundError(f"Local source file not found: {src_path}")
        size = src_path.stat().st_size

        def _stream_upload() -> str:
            deadline = time.monotonic() + self._timeout_seconds
            with src_path.open("rb") as in_fh:
                bounded_reader = _DeadlineBinaryReader(
                    in_fh,
                    deadline=deadline,
                    timeout_seconds=self._timeout_seconds,
                )
                with self._blob_session():
                    result = blob_sync.put_blob(
                        safe_key,
                        bounded_reader,
                        access=self._access,
                        content_length=size,
                        content_type=content_type,
                        add_random_suffix=False,
                        allow_overwrite=True,
                    )
            return f"vercel-blob://{result.pathname}"

        try:
            return self._run_with_retries("upload_from_path", _stream_upload)
        except BaseException:
            if "/staging/" in safe_key:
                self._cleanup_aborted_upload(safe_key)
            raise

    def copy_object(self, src_key: str, dest_key: str) -> str:
        safe_src = _validate_org_key(src_key)
        safe_dest = _validate_org_key(dest_key)

        def _copy() -> Any:
            with self._blob_session():
                return blob_sync.copy_blob(
                    safe_src,
                    safe_dest,
                    access=self._access,
                    allow_overwrite=True,
                )

        result = self._run_with_retries("copy_object", _copy)
        return f"vercel-blob://{result.pathname}"

    def delete_object(self, key: str) -> None:
        safe_key = _validate_org_key(key)

        def _delete() -> None:
            with self._blob_session():
                blob_sync.delete_blob(safe_key)

        try:
            self._run_with_retries("delete_object", _delete)
        except ObjectNotFoundError:
            return

    def ensure_bucket_exists(self) -> None:
        try:
            self._credentials_factory()
        except BlobCredentialsError as exc:
            raise StorageProviderError(
                "Vercel Blob credentials missing (BLOB_READ_WRITE_TOKEN or OIDC + BLOB_STORE_ID)"
            ) from exc

    def check_ready(self) -> bool:
        self.ensure_bucket_exists()
        try:
            self.head_object(self._HEALTHCHECK_SENTINEL)
        except ObjectNotFoundError:
            return True
        return True


def get_storage_backend() -> StorageBackend:
    """Return configured Object Storage backend."""
    settings = get_settings()
    if settings.storage_backend == "local":
        return LocalFilesystemStorageBackend()
    if settings.storage_backend == "vercel_blob":
        return VercelBlobStorageBackend()
    return S3StorageBackend()
