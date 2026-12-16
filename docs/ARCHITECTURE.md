# CLOUDPULSE Architecture

CLOUDPULSE separates public ingress, BFF session termination, FastAPI FinOps domain services, tenant-isolated PostgreSQL storage, Redis revocation/rate-limiting, and private object storage while preserving full parity between local Docker development and serverless Vercel Hobby deployment.

---

## 1. Deployed Serverless Topology (Vercel Services + Zero-Cost Cloud)

```mermaid
flowchart LR
    Browser["Browser Client (HTTPS)"] -->|"/api/bff/*, App Routes"| NextJS["Next.js 16.5.1 BFF Service (frontend)\n18 Node.js 26.x Functions\nHttpOnly Cookies + CSRF"]
    Browser -->|"/api/v1/*, /health, /ready"| Edge["Vercel Edge Routing (iad1)"]
    Edge --> FastAPI
    NextJS -->|"Private Service Binding\nBACKEND_INTERNAL_URL"| FastAPI["FastAPI Service (backend)\nPython 3.12 · 317 MB Large Function\nmaxDuration 300s · DB_USE_NULL_POOL=true"]
    FastAPI -->|"TLS Pooled (-pooler)\ncloudpulse_app (NOBYPASSRLS)"| Neon["Neon PostgreSQL 16.16 Free\naws-us-east-1 · 19 FORCE RLS Tables"]
    FastAPI -->|"TLS 1.3 (rediss://)\nNo Idle PING"| Upstash["Upstash Redis Free\nus-east-1 · JTI Revocation + Lua Rate Limits"]
    FastAPI -->|"Private Token I/O\nRaw + Canonical Parquet"| Blob["Private Vercel Blob\niad1 · store_VXPQcCJyCRA1Cgz5"]
    Browser -->|"Client Direct Encrypted Upload\n(via /api/bff/v1/ingestion/blob-upload)"| Blob
    Cron["Vercel Daily Cron\n0 2 * * * UTC"] -->|"CRON_SECRET Bearer\n/api/v1/internal/ingestion/reconcile-stale"| FastAPI
```

---

## 2. Core Data & Ingestion Pipeline (`OBSERVE -> EXPLAIN -> DECIDE -> SIMULATE -> VERIFY`)

1. **Upload Authorization (`authorize-client` / `presign`):**
   - Validates extension (`.csv`, `.csv.gz`, `.parquet`), MIME type, byte bounds, and filename sanitization.
   - Mints a short-lived tenant-scoped staging key: `orgs/{org_id}/staging/{upload_id}/{filename}`.
   - On Vercel Blob, `/api/bff/v1/ingestion/blob-upload` verifies CSRF + session and returns a scoped `@vercel/blob/client` token without exposing `BLOB_READ_WRITE_TOKEN` to the browser.
2. **Validation & Normalization (`backend/app/modules/ingestion/pipeline.py`):**
   - Atomically claims job (`queued`/`failed` -> `validating`) via PostgreSQL `UPDATE ... RETURNING`.
   - Enforces magic bytes (`PAR1` / Gzip `1F 8B`), decompression caps (`500 MiB`), and gzip ratio (`<= 25x` anti-zip-bomb).
   - Computes file SHA-256 and skips duplicate previously completed imports (`duplicate_skipped`).
   - Normalizes **FOCUS 1.2**, **AWS CUR 2.0**, **Azure Cost Management**, and **GCP BigQuery** billing rows using `Polars` (`infer_schema_length=0` exact string reading) + `Decimal` `NUMERIC(18, 6)` quantization + deterministic SHA-256 row `idempotency_hash` + FX normalization (`fx_rates`).
   - Writes canonical Apache Parquet snapshots (`orgs/{org_id}/canonical/...`) for DuckDB queries and bulk-inserts into partitioned `canonical_cost_records` + `cost_daily_rollups`.
   - Reconciles `ABS(SUM(billed_cost) - raw_sum)` within `0.01%` tolerance, records immutable audit log events, and purges stale analytics Redis keys via non-blocking `SCAN`.
3. **FinOps Intelligence Modules:**
   - **Analytics & Explorer:** PostgreSQL rollups + partitioned records + DuckDB Parquet scans + CSV formula-sanitized export (`/api/v1/analytics/export.csv`).
   - **Anomalies & Waste Intelligence:** STL seasonal decomposition + Median Absolute Deviation (MAD Z-score), idle/unattached/gp2->gp3/commitment-gap rules, PVM (Price/Volume/Mix) variance attribution.
   - **Forecasting & Budgets:** `AutoETS` P10/P50/P90 forecasts with rolling-origin backtest metrics (`WAPE`, `MAE`) and budget threshold/burn-rate breach alerts.
   - **Optimization Studio & Savings Ledger:** Interactive What-If simulation, saved scenarios, and closed-loop post-implementation realization tracking.

---

## 3. Database Schema Strategy

- **Partitioning:** `canonical_cost_records` is range-partitioned by `charge_period_start` with monthly partitions extending through 2027 (`20261210_0007`).
- **Tenant Isolation:** `19` tenant-scoped tables enforce `ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY` (`17` regular tables + `2` partitioned tables/partitions), scoped per-transaction via `set_config('app.current_tenant_id', :org_id, true)`.
- **Role Split:** Application runtime connects strictly as non-owner `cloudpulse_app` (`NOBYPASSRLS`). Direct owner role (`neondb_owner`) is reserved solely for controlled out-of-band Alembic migrations (`MIGRATION_DATABASE_URL`, `RUN_MIGRATIONS_ON_STARTUP=false`).
