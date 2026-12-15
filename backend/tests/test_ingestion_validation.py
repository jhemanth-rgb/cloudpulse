import gzip
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.modules.ingestion.sanitizer import sanitize_csv_cell, sanitize_filename
from app.modules.ingestion.validator import (
    UploadValidationError,
    detect_file_format_from_name,
    validate_file_on_disk,
)


def test_filename_and_csv_formula_sanitization() -> None:
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("..//weird file (2025).csv.gz") == "weird_file_2025_.csv.gz"
    assert sanitize_filename("...") == "billing_export.csv"

    assert sanitize_csv_cell("=cmd|' /C calc'!A0") == "'=cmd|' /C calc'!A0"
    assert sanitize_csv_cell("+SUM(A1:A5)") == "'+SUM(A1:A5)"
    assert sanitize_csv_cell("-2+3") == "'-2+3"
    assert sanitize_csv_cell("@HYPERLINK(1)") == "'@HYPERLINK(1)"
    assert sanitize_csv_cell("AmazonEC2") == "AmazonEC2"
    assert sanitize_csv_cell(None) == ""


def test_file_format_and_mime_validation() -> None:
    assert detect_file_format_from_name("aws_cur.csv", "text/csv") == "csv"
    assert detect_file_format_from_name("aws_cur.csv.gz", "application/gzip") == "csv_gz"
    assert (
        detect_file_format_from_name("focus_export.parquet", "application/octet-stream")
        == "parquet"
    )

    with pytest.raises(UploadValidationError) as exc_ext:
        detect_file_format_from_name("payload.exe", "application/octet-stream")
    assert exc_ext.value.code == "INVALID_FILE_EXTENSION"

    with pytest.raises(UploadValidationError) as exc_mime:
        detect_file_format_from_name("billing.csv", "application/x-msdownload")
    assert exc_mime.value.code == "UNSUPPORTED_MEDIA_TYPE"


def test_reject_invalid_magic_bytes_and_empty_files(tmp_path: Path) -> None:
    empty_file = tmp_path / "empty.csv"
    empty_file.write_bytes(b"")
    with pytest.raises(UploadValidationError) as exc_empty:
        validate_file_on_disk(empty_file, expected_format="csv")
    assert exc_empty.value.code == "EMPTY_FILE"

    fake_parquet = tmp_path / "fake.parquet"
    fake_parquet.write_bytes(b"NOT_PARQUET_BYTES_HERE")
    with pytest.raises(UploadValidationError) as exc_pq:
        validate_file_on_disk(fake_parquet, expected_format="parquet")
    assert exc_pq.value.code == "INVALID_PARQUET_MAGIC"

    fake_gz = tmp_path / "fake.csv.gz"
    fake_gz.write_bytes(b"BilledCost,EffectiveCost\n1.0,1.0\n")
    with pytest.raises(UploadValidationError) as exc_gz:
        validate_file_on_disk(fake_gz, expected_format="csv_gz")
    assert exc_gz.value.code == "INVALID_GZIP_MAGIC"

    binary_csv = tmp_path / "binary.csv"
    binary_csv.write_bytes(b"\xff\xfe\xfd,ServiceName\n")
    with pytest.raises(UploadValidationError) as exc_bin:
        validate_file_on_disk(binary_csv, expected_format="csv")
    assert exc_bin.value.code == "INVALID_CSV_ENCODING"


def test_gzip_expansion_ratio_zip_bomb_protection(tmp_path: Path) -> None:
    # ~1.6 MiB of repetitive CSV rows compresses to < 5 KB (> 300x ratio, far above max 25x)
    bomb_path = tmp_path / "bomb.csv.gz"
    out_csv = tmp_path / "extracted.csv"
    payload = b"col1,col2\n" + (b"0,0\n" * 400_000)
    with gzip.open(bomb_path, "wb") as gz:
        gz.write(payload)

    settings = get_settings()
    assert bomb_path.stat().st_size * settings.max_gzip_expansion_ratio < len(payload)

    with pytest.raises(UploadValidationError) as exc_bomb:
        validate_file_on_disk(bomb_path, expected_format="csv_gz", extracted_csv_dest=out_csv)
    assert exc_bomb.value.code == "ZIP_BOMB_DETECTED"
