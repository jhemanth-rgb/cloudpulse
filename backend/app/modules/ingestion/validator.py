import gzip
import hashlib
from pathlib import Path
from typing import Literal

from app.core.config import get_settings

FileFormat = Literal["csv", "csv_gz", "parquet"]

ALLOWED_CONTENT_TYPES = {
    "text/csv",
    "application/csv",
    "application/vnd.ms-excel",
    "application/gzip",
    "application/x-gzip",
    "application/octet-stream",
    "application/vnd.apache.parquet",
    "application/parquet",
}


class UploadValidationError(Exception):
    """Non-retryable validation failure for malformed, oversized, or malicious uploads."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def detect_file_format_from_name(filename: str, content_type: str | None = None) -> FileFormat:
    """Validate filename extension and MIME type allowlist."""
    lower = filename.lower()
    if content_type and content_type.split(";")[0].strip().lower() not in ALLOWED_CONTENT_TYPES:
        raise UploadValidationError(
            "UNSUPPORTED_MEDIA_TYPE",
            f"Unsupported content type '{content_type}'. Allowed: CSV, gzipped CSV, or Parquet.",
        )

    if lower.endswith(".csv.gz"):
        return "csv_gz"
    if lower.endswith(".csv"):
        return "csv"
    if lower.endswith(".parquet"):
        return "parquet"
    raise UploadValidationError(
        "INVALID_FILE_EXTENSION",
        "Only .csv, .csv.gz, and .parquet billing exports are supported.",
    )


def validate_file_on_disk(
    file_path: Path,
    *,
    expected_format: FileFormat,
    extracted_csv_dest: Path | None = None,
) -> tuple[str, int, int]:
    """Validate size limits, magic bytes, zip-bomb ratio, and compute SHA-256.

    Returns:
        (sha256_hex, compressed_size_bytes, uncompressed_size_bytes)
    If `expected_format == "csv_gz"` and `extracted_csv_dest` is provided, writes validated
    uncompressed UTF-8 CSV stream to `extracted_csv_dest` during the same pass.
    """
    settings = get_settings()
    if not file_path.is_file():
        raise UploadValidationError("FILE_MISSING", "Staged upload file not found.")

    compressed_size = file_path.stat().st_size
    if compressed_size <= 0:
        raise UploadValidationError("EMPTY_FILE", "Uploaded billing file is empty.")
    if compressed_size > settings.max_upload_bytes:
        raise UploadValidationError(
            "FILE_TOO_LARGE",
            f"File size {compressed_size} bytes exceeds limit {settings.max_upload_bytes} bytes.",
        )

    sha256 = hashlib.sha256()
    with file_path.open("rb") as f:
        head = f.read(65536)
        sha256.update(head)
        while chunk := f.read(1024 * 1024):
            sha256.update(chunk)

    checksum = sha256.hexdigest()

    if expected_format == "parquet":
        if len(head) < 8 or not head.startswith(b"PAR1"):
            raise UploadValidationError(
                "INVALID_PARQUET_MAGIC", "File does not start with valid Parquet PAR1 magic bytes."
            )
        with file_path.open("rb") as f:
            f.seek(-4, 2)
            tail = f.read(4)
        if tail != b"PAR1":
            raise UploadValidationError(
                "INVALID_PARQUET_MAGIC", "File does not end with valid Parquet PAR1 magic bytes."
            )
        return checksum, compressed_size, compressed_size

    if expected_format == "csv":
        _validate_csv_header_bytes(head)
        return checksum, compressed_size, compressed_size

    # expected_format == "csv_gz"
    if len(head) < 2 or head[:2] != b"\x1f\x8b":
        raise UploadValidationError(
            "INVALID_GZIP_MAGIC", "File does not start with valid Gzip magic bytes (1F 8B)."
        )

    uncompressed_total = 0
    header_checked = False
    out_fh = extracted_csv_dest.open("wb") if extracted_csv_dest else None
    try:
        with gzip.open(file_path, "rb") as gz:
            while chunk := gz.read(256 * 1024):
                uncompressed_total += len(chunk)
                if uncompressed_total > settings.max_uncompressed_bytes:
                    raise UploadValidationError(
                        "UNCOMPRESSED_SIZE_EXCEEDED",
                        "Decompressed CSV exceeds maximum permitted size limit.",
                    )
                # Enforce expansion ratio guard once decompressed stream exceeds 1 MiB
                if (
                    uncompressed_total > 1_048_576
                    and (uncompressed_total / max(compressed_size, 1))
                    > settings.max_gzip_expansion_ratio
                ):
                    raise UploadValidationError(
                        "ZIP_BOMB_DETECTED",
                        "Gzip expansion ratio exceeded safety threshold (possible zip bomb).",
                    )
                if not header_checked:
                    _validate_csv_header_bytes(chunk[:65536])
                    header_checked = True
                if out_fh is not None:
                    out_fh.write(chunk)
    except (OSError, EOFError, gzip.BadGzipFile) as exc:
        raise UploadValidationError("CORRUPT_GZIP", f"Malformed gzip archive: {exc}") from exc
    finally:
        if out_fh is not None:
            out_fh.close()

    if not header_checked:
        raise UploadValidationError("EMPTY_GZIP", "Gzipped CSV contains no readable data.")

    return checksum, compressed_size, uncompressed_total


def _validate_csv_header_bytes(sample: bytes) -> None:
    """Ensure sample decodes cleanly as UTF-8 and contains a comma-separated header."""
    if sample.startswith(b"\xef\xbb\xbf"):
        sample = sample[3:]
    try:
        decoded = sample.decode("utf-8")
    except UnicodeDecodeError:
        # Allow a partial trailing multi-byte char at exact 64KB boundary
        try:
            decoded = sample[:-4].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise UploadValidationError(
                "INVALID_CSV_ENCODING", "CSV file must be valid UTF-8 text."
            ) from exc

    first_line = decoded.splitlines()[0] if decoded.splitlines() else ""
    if "," not in first_line or len(first_line.strip()) < 3:
        raise UploadValidationError(
            "MALFORMED_CSV_HEADER", "CSV file is missing a valid comma-delimited header row."
        )
