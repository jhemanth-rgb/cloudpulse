# CLOUDPULSE — Stage 4 Completion Report

**Stage:** Stage 4 — Production-Grade Billing Ingestion Engine  
**Status:** Complete (Stopped prior to Stage 5 as instructed)  
**Verification Date:** 2026-12-10  

---

## 1. Implemented Functionality

### A. S3-Compatible Object Storage & MinIO Infrastructure
- Added local S3-compatible object storage (`cgr.dev/chainguard/minio:latest`) in `docker-compose.yml` exposing S3 API on `:9000` (with `MINIO_API_CORS_ALLOW_ORIGIN=http://localhost:3000` for browser direct-PUT uploads) and Console on `:9001`, backed by persistent volume `minio_data`.
- Implemented `StorageBackend` protocol and concrete `S3StorageBackend` + `LocalFilesystemStorageBackend` in `backend/app/core/storage.py`:
  - Presigned upload URLs (`generate_presigned_put_url`) and download URLs (`generate_presigned_get_url`) signed with `s3v4` against `S3_PUBLIC_ENDPOINT_URL` while internal backend/worker operations communicate over `S3_ENDPOINT_URL`.
  - Strict tenant-scoped key enforcement (`_validate_org_key` requiring `orgs/{organization_id}/...` and blocking path traversal).
  - Automatic idempotent bucket creation (`ensure_bucket_exists`) and readiness probe integration in `GET /ready` (`postgres`, `redis`, `storage`).
  - Raw object storage credentials are never returned to the frontend.

### B. Security-Hardened Upload Validation & File Guardrails
- Implemented in `backend/app/modules/ingestion/validator.py` and `sanitizer.py`:
  - Filename traversal stripping (`sanitize_filename`) and CSV formula-injection neutralization (`sanitize_csv_cell` prefixing `'=`/`'+'`/`'-'`/`'@'`/`\t`/`\r`).
  - Extension & MIME allowlist verification for `.csv`, `.csv.gz`, and `.parquet`.
  - Upload byte size ceiling (`MAX_UPLOAD_BYTES = 104,857,600`), uncompressed size ceiling (`MAX_UNCOMPRESSED_BYTES = 524,288,000`), and row ceiling (`MAX_ROWS_PER_IMPORT = 5,000,000`).
  - Binary magic-byte inspection (`PAR1` header & footer for Parquet; `1F 8B` for Gzip; UTF-8 + comma-header validation for CSV).
  - Zip-bomb expansion-ratio protection (`MAX_GZIP_EXPANSION_RATIO = 25.0` enforced once decompressed stream exceeds 1 MiB).
  - Full-stream SHA-256 checksum computation (`char(64)`) for file-level idempotency.

### C. FOCUS 1.x Normalization & Multi-Provider Adapters
- Implemented provider-independent canonical model preserving separate `billed_cost`, `effective_cost`, `list_cost`, `contracted_cost` in PostgreSQL `NUMERIC(18,6)` and exact Python `Decimal`, plus FX conversion (`normalized_currency`, `fx_rate_applied`, `billed_cost_normalized`, `effective_cost_normalized`) and complete unmapped field preservation inside `provider_extensions` (`JSONB`):
  - `FocusSchemaAdapter` (`focus_1_x`) — native FOCUS 1.0–1.2 single- and multi-provider exports.
  - `AwsCur2Adapter` (`aws_cur_2_0`) — AWS Cost and Usage Report 2.0 separating `line_item_unblended_cost` vs Savings Plan / Reservation effective cost.
  - `AzureCostExportAdapter` (`azure_amortized_csv` / `azure_actual_csv`) — Azure Cost Management Actual vs Amortized cost distinction with explicit parity warnings when unamortized.
  - `GcpBigQueryAdapter` (`gcp_detailed_bq` / `gcp_standard_bq`) — GCP Standard/Detailed usage exports handling credits offsets and flagging omitted resource IDs on Standard exports.
  - *(Note: Direct cloud API polling connectors remain scaffolded metadata from Stage 3 and are not claimed complete in Stage 4; file-import ingestion is the functional path.)*

### D. Asynchronous ARQ Ingestion Pipeline & Integrity Guarantees
- Executed asynchronously via `process_billing_import` (`backend/app/worker/main.py`) invoking `run_ingestion_job` (`backend/app/modules/ingestion/pipeline.py`):
  `UPLOAD → VALIDATE → PARSE (Polars LazyFrame) → NORMALIZE → DEDUPLICATE → STORE → AGGREGATE`
- Idempotency & concurrency safety:
  - File-level SHA-256 deduplication skips already-completed identical uploads (`status = duplicate_skipped`) without double-counting.
  - Worker re-delivery idempotency guard skips already-completed jobs without overwriting terminal status.
  - Row-level deterministic SHA-256 `idempotency_hash` deduplication within imports and immutable `source_row_ref` + `raw_file_id` lineage.
  - PostgreSQL advisory locks (`pg_advisory_xact_lock`) serialize concurrent imports targeting the same `(organization_id, provider_key, billing_period_start)`.
  - Open-month snapshot replacement atomically deactivates prior open snapshots (`is_active_snapshot = false`), increments `snapshot_version`, and rebuilds `cost_daily_rollups`.
  - Canonical Snappy-compressed Parquet snapshots persisted to object storage under `orgs/{org_id}/canonical/provider=.../billing_period=.../job-{id}.parquet`.
  - Automated reconciliation verifies DB inserted sum against raw parsed billed cost within `< 0.01%` tolerance, records `reconciliation_delta`, logs explicit `data_completeness_flags`, writes immutable audit logs, and invalidates Redis cache keys.

### E. Analytical Engine (PostgreSQL + DuckDB) & REST API
- Implemented `backend/app/modules/analytics/` providing tenant-isolated analytics backed by `cost_daily_rollups`, `canonical_cost_records`, and vectorized DuckDB Parquet queries:
  - `GET /api/v1/analytics/summary`
  - `GET /api/v1/analytics/timeseries`
  - `GET /api/v1/analytics/breakdown`
  - `GET /api/v1/analytics/records`
  - `GET /api/v1/analytics/parquet-summary` (DuckDB `read_parquet(...)` directly over tenant-owned Parquet artifacts)
  - `GET /api/v1/analytics/export.csv` (formula-injection-sanitized CSV download)
- Implemented `backend/app/modules/ingestion/router.py`:
  - `POST /api/v1/ingestion/uploads/presign`
  - `POST /api/v1/ingestion/uploads/complete`
  - `GET /api/v1/ingestion/jobs`
  - `GET /api/v1/ingestion/jobs/{job_id}`
  - `GET /api/v1/ingestion/freshness`

### F. Frontend Integration
- `frontend/src/app/imports/page.tsx`: Upload interface (provider hint, open/closed month selector, presigned PUT upload directly to MinIO, live polling of background import progress, validation/failure surfacing, imported row counts, reconciliation delta, and provider freshness/parity indicators).
- `frontend/src/app/overview/page.tsx`: Live KPI cards honoring global `EffectiveCost` / `BilledCost` toggle, stacked daily provider bar chart (`PulseChart` / Apache ECharts), provider distribution bars, top cloud services chart, and honest `EmptyState` linking to `/imports` when no data exists.
- `frontend/src/app/explorer/page.tsx`: Multi-dimensional breakdown table (`service_name`, `provider_key`, `service_category`, `sub_account_id`, `region_id`, `charge_category`, `billing_period`), DuckDB Parquet execution metrics banner, paginated canonical line items with slide-out provenance & `provider_extensions` inspector drawer, and sanitized CSV export.
- `frontend/src/components/layout/AppShell.tsx` & `frontend/src/lib/types.ts`: Added `Billing Imports` navigation item and full TypeScript API contracts.

---

## 2. Database Schema & Migration Status

- Applied Alembic migration `20261210_0002` (`backend/alembic/versions/20261210_0002_stage4_billing_ingestion.py`), current head verified via `alembic current`: `20261210_0002 (head)`.
- Tables created:
  - `cost_centers`, `cost_center_rules`
  - `raw_billing_files` (`UNIQUE (organization_id, sha256_checksum)`)
  - `billing_import_jobs`
  - `fx_rates` (seeded with 10 reference pairs including `USD`, `EUR`, `GBP`, `INR`, `JPY`, `CAD`, `AUD`, `SGD`, `CHF`, `SEK`)
  - `canonical_cost_records` — monthly `RANGE` partitioned on `charge_period_start` (`2024_01` through `2027_12` + `canonical_cost_records_default`), separating `billed_cost` and `effective_cost` as `NUMERIC(18,6)` alongside FX-normalized columns, `tags` (`JSONB`), and `provider_extensions` (`JSONB`).
  - `cost_daily_rollups` — monthly `RANGE` partitioned on `usage_date` (`2024_01` through `2027_12` + `cost_daily_rollups_default`).
- Row-Level Security:
  - `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` enabled on all 6 tenant-scoped Stage 4 tables (`cost_centers`, `cost_center_rules`, `raw_billing_files`, `billing_import_jobs`, `canonical_cost_records`, `cost_daily_rollups`) using `organization_id = app_current_org_id()`.
  - Verified full Alembic `upgrade` → `downgrade` → `upgrade` round-trip via `tests/test_migrations.py`.

---

## 3. Files Created & Modified

### Created
- `backend/app/core/storage.py`
- `backend/alembic/versions/20261210_0002_stage4_billing_ingestion.py`
- `backend/app/modules/ingestion/__init__.py`
- `backend/app/modules/ingestion/models.py`
- `backend/app/modules/ingestion/schemas.py`
- `backend/app/modules/ingestion/sanitizer.py`
- `backend/app/modules/ingestion/validator.py`
- `backend/app/modules/ingestion/repository.py`
- `backend/app/modules/ingestion/pipeline.py`
- `backend/app/modules/ingestion/service.py`
- `backend/app/modules/ingestion/router.py`
- `backend/app/modules/ingestion/adapters/__init__.py`
- `backend/app/modules/ingestion/adapters/base.py`
- `backend/app/modules/ingestion/adapters/focus_adapter.py`
- `backend/app/modules/ingestion/adapters/aws_adapter.py`
- `backend/app/modules/ingestion/adapters/azure_adapter.py`
- `backend/app/modules/ingestion/adapters/gcp_adapter.py`
- `backend/app/modules/ingestion/adapters/registry.py`
- `backend/app/modules/analytics/__init__.py`
- `backend/app/modules/analytics/schemas.py`
- `backend/app/modules/analytics/repository.py`
- `backend/app/modules/analytics/duckdb_service.py`
- `backend/app/modules/analytics/service.py`
- `backend/app/modules/analytics/router.py`
- `backend/tests/test_ingestion_validation.py`
- `backend/tests/test_adapters_and_precision.py`
- `backend/tests/test_ingestion_pipeline_e2e.py`
- `backend/tests/test_analytics_and_duckdb.py`
- `frontend/src/app/imports/page.tsx`
- `scripts/benchmark_ingestion.py`
- `docs/STAGE_4_COMPLETION_REPORT.md`

### Modified
- `.env.example`, `.env`, `docker-compose.yml`
- `backend/pyproject.toml`
- `backend/alembic/env.py`
- `backend/app/core/config.py`, `backend/app/main.py`
- `backend/app/modules/health/router.py`, `backend/app/worker/main.py`
- `frontend/src/lib/types.ts`, `frontend/src/components/layout/AppShell.tsx`
- `frontend/src/app/overview/page.tsx`, `frontend/src/app/explorer/page.tsx`
- `scripts/verify_stack.sh`

---

## 4. Verification & Test Results

Executed via `./scripts/verify_stack.sh`:

| Check | Scope | Result |
|---|---|---|
| `pytest -v` | All Stage 3 regression + Stage 4 validation, adapter, E2E worker, partition routing, RLS, DuckDB, and CSV export tests | **22 passed, 0 failed** (4.47s) |
| `ruff check app tests` | Lint rules (`E`, `F`, `I`, `UP`, `B`, `S`, `ASYNC`) across app & tests | **All checks passed** (0 errors) |
| `ruff format --check app tests` | Formatting check across 73 Python files | **73 files formatted** |
| `bandit -r app -ll` | Medium/High security scan across 5,681 LOC | **0 issues identified** (0 `#nosec`) |
| `mypy app` | Static type checking across 63 source files | **Success: no issues found** |
| Frontend Builder + Checks | `npm run build`, `npx tsc --noEmit`, `npm run lint` (`eslint .`) | **Passed** (0 errors) |
| Live Health Probe | `GET http://localhost:8000/ready` | `{"status":"ready","checks":{"postgres":"ok","redis":"ok","storage":"ok"}}` |

---

## 5. Reproducible Multi-Size Ingestion Benchmark

Executed inside `cloudpulse-backend` container via:
```bash
docker compose exec -T -e ENVIRONMENT=test backend python - < scripts/benchmark_ingestion.py
```

**Methodology:** Deterministic synthetic FOCUS 1.2 CSV exports spanning 4 cloud services across AWS, Azure, and GCP (`1,000`, `10,000`, and `50,000` rows) were staged in MinIO, processed end-to-end through `run_ingestion_job` (validation → Polars scan → normalization/FX → Snappy Parquet export to MinIO → PostgreSQL partitioned `INSERT` under `FORCE ROW LEVEL SECURITY` → daily rollup aggregation → reconciliation), and queried back from both PostgreSQL (`cost_daily_rollups`) and DuckDB (`read_parquet`).

| Input Rows | CSV Size (Bytes) | End-to-End Ingest (ms) | DB Insert (ms) | Processing & Storage Overhead (ms) | Throughput (rows/s) | Peak Python Heap (`tracemalloc` MB) | Process Peak RSS (MB) | PG Rollup Query (ms) | DuckDB Parquet Query (ms) | Reconciliation Diff (USD) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 208,212 | 567.33 | 55.40 | 511.93 | 1,762.6 | 7.01 | 196.77 | 19.37 | 15.20 | 0.000000 |
| 10,000 | 2,090,112 | 3,906.33 | 492.84 | 3,413.49 | 2,559.9 | 51.32 | 315.43 | 5.78 | 17.54 | 0.000000 |
| 50,000 | 10,494,112 | 19,957.22 | 2,503.53 | 17,453.69 | 2,505.4 | 255.54 | 836.64 | 5.60 | 33.23 | 0.000000 |

Exact financial verification at all 3 scales:
- **1,000 rows:** Expected `$1142.500000` = PostgreSQL `$1142.500000` = DuckDB `$1142.500000` (`diff = 0.000000`).
- **10,000 rows:** Expected `$11425.000000` = PostgreSQL `$11425.000000` = DuckDB `$11425.000000` (`diff = 0.000000`).
- **50,000 rows:** Expected `$57125.000000` = PostgreSQL `$57125.000000` = DuckDB `$57125.000000` (`diff = 0.000000`).

---

## 6. Known Issues & Engineering Observations

1. **PostgreSQL `COPY FROM` vs `FORCE ROW LEVEL SECURITY`:** PostgreSQL 16 rejects `COPY FROM` against tables enforcing Row-Level Security (`FeatureNotSupportedError: COPY FROM not supported with row-level security`). To preserve strict `FORCE ROW LEVEL SECURITY` for the least-privilege `cloudpulse_app` role without bypassing RLS, ingestion uses pipelined binary `asyncpg.Connection.executemany` parameterized `INSERT` statements (~2.50s for 50k rows).
2. **Row-Wise Normalization Memory & CPU:** Currently `pipeline.py` iterates normalized Python dataclasses (`CanonicalRecordDraft`) across chunks while accumulating rows for Parquet output (~255.5 MB `tracemalloc` heap / ~836.6 MB RSS at 50k rows). Moving Parquet writes to incremental PyArrow row-group writers and vectorizing simple column mappings in Polars expressions is recommended before scaling single imports past ~250k–500k rows.
3. **Container Image Note for MinIO:** Docker Hub `minio/minio` anonymous pulls failed in our environment; `docker-compose.yml` uses `cgr.dev/chainguard/minio:latest` cleanly, with idempotent bucket provisioning performed automatically in `S3StorageBackend.ensure_bucket_exists()`.
4. **Redis Client Deprecation Warnings:** Test logs emit `DeprecationWarning: Call to deprecated close. (Use aclose() instead)` from `redis.asyncio` (`app/core/redis.py` and `app/modules/ingestion/service.py`); functional behavior is unaffected.

---

## 7. Remaining Work (Stage 5+ Scope)

- Stage 5 intelligence engines: Cost Intelligence Engine (Price–Volume–Mix variance decomposition), Waste Intelligence Engine, Forecasting Engine (StatsForecast P10/P50/P90 + STL/MAD anomaly detection), Optimization Studio what-if simulator, and Savings Ledger outcome verification.
- Direct automated cloud connector sync jobs (AWS S3 CUR pull, Azure Storage export pull, GCP BigQuery export pull) building on Stage 3's encrypted credential envelope.
- Interactive Playwright browser E2E verification once Stage 5 analytics modules and UI workflows are complete.
