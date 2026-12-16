import tempfile
import time
import uuid
from decimal import Decimal
from pathlib import Path

import duckdb

from app.core.storage import ObjectNotFoundError, StorageBackend, validate_org_key
from app.modules.analytics.schemas import (
    ParquetAnalyticsResponse,
    ParquetServiceItem,
    ProviderCostItem,
)


def _extract_object_key(uri_or_key: str) -> str:
    if uri_or_key.startswith("s3://"):
        # s3://<bucket>/<key>
        without_scheme = uri_or_key[len("s3://") :]
        _, _, key = without_scheme.partition("/")
        return key
    if uri_or_key.startswith("local://"):
        return uri_or_key[len("local://") :]
    if uri_or_key.startswith("vercel-blob://"):
        return uri_or_key[len("vercel-blob://") :]
    return uri_or_key.lstrip("/")


def query_parquet_summary(
    *,
    organization_id: uuid.UUID,
    parquet_keys: list[str],
    storage: StorageBackend,
) -> ParquetAnalyticsResponse:
    """Query tenant-owned canonical Parquet snapshots directly via DuckDB."""
    started = time.perf_counter()
    if not parquet_keys:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        return ParquetAnalyticsResponse(
            files_scanned=0,
            total_rows=0,
            total_billed_cost=Decimal("0"),
            total_effective_cost=Decimal("0"),
            by_provider=[],
            top_services=[],
            query_duration_ms=round(elapsed_ms, 2),
        )

    local_paths: list[str] = []

    with tempfile.TemporaryDirectory(prefix="cloudpulse_duckdb_") as tmpdir:
        tmp_root = Path(tmpdir)
        for idx, raw_uri in enumerate(parquet_keys):
            key = _extract_object_key(raw_uri)
            validate_org_key(key, expected_organization_id=organization_id)
            dest = tmp_root / f"part_{idx}.parquet"
            try:
                storage.download_to_path(key, dest)
                local_paths.append(str(dest))
            except ObjectNotFoundError:
                continue

        if not local_paths:
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            return ParquetAnalyticsResponse(
                files_scanned=0,
                total_rows=0,
                total_billed_cost=Decimal("0"),
                total_effective_cost=Decimal("0"),
                by_provider=[],
                top_services=[],
                query_duration_ms=round(elapsed_ms, 2),
            )

        conn = duckdb.connect(database=":memory:")
        try:
            # Read normalized Parquet files with exact decimal/numeric aggregation.
            totals_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS cnt,
                    COALESCE(SUM(CAST(billed_cost_normalized AS DECIMAL(18,6))), 0) AS billed,
                    COALESCE(SUM(CAST(effective_cost_normalized AS DECIMAL(18,6))), 0) AS effective
                FROM read_parquet(?)
                """,
                [local_paths],
            ).fetchone()

            total_rows = int(totals_row[0]) if totals_row else 0
            q6 = Decimal("0.000001")
            total_billed = (Decimal(str(totals_row[1])) if totals_row else Decimal("0")).quantize(
                q6
            )
            total_effective = (
                Decimal(str(totals_row[2])) if totals_row else Decimal("0")
            ).quantize(q6)

            provider_rows = conn.execute(
                """
                SELECT
                    provider_key,
                    COALESCE(SUM(CAST(billed_cost_normalized AS DECIMAL(18,6))), 0) AS billed,
                    COALESCE(SUM(CAST(effective_cost_normalized AS DECIMAL(18,6))), 0) AS effective,
                    COUNT(*) AS cnt
                FROM read_parquet(?)
                GROUP BY provider_key
                ORDER BY effective DESC, provider_key ASC
                """,
                [local_paths],
            ).fetchall()

            service_rows = conn.execute(
                """
                SELECT
                    provider_key,
                    service_name,
                    COALESCE(SUM(CAST(billed_cost_normalized AS DECIMAL(18,6))), 0) AS billed,
                    COALESCE(SUM(CAST(effective_cost_normalized AS DECIMAL(18,6))), 0) AS effective,
                    COUNT(*) AS cnt
                FROM read_parquet(?)
                GROUP BY provider_key, service_name
                ORDER BY effective DESC, service_name ASC
                LIMIT 15
                """,
                [local_paths],
            ).fetchall()
        finally:
            conn.close()

    by_provider = [
        ProviderCostItem(
            provider_key=str(r[0]),
            billed_cost=Decimal(str(r[1])),
            effective_cost=Decimal(str(r[2])),
            record_count=int(r[3]),
            share_percent=(
                round(float(Decimal(str(r[2])) / total_effective * 100), 2)
                if total_effective > 0
                else 0.0
            ),
        )
        for r in provider_rows
    ]

    top_services = [
        ParquetServiceItem(
            provider_key=str(r[0]),
            service_name=str(r[1]),
            billed_cost=Decimal(str(r[2])),
            effective_cost=Decimal(str(r[3])),
            record_count=int(r[4]),
        )
        for r in service_rows
    ]

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return ParquetAnalyticsResponse(
        files_scanned=len(local_paths),
        total_rows=total_rows,
        total_billed_cost=total_billed,
        total_effective_cost=total_effective,
        by_provider=by_provider,
        top_services=top_services,
        query_duration_ms=round(elapsed_ms, 2),
    )
