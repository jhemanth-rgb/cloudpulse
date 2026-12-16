# CLOUDPULSE — Persistent Zero-Cost Staging Architecture (Priority 3)

**Date:** December 15, 2026  
**Baseline:** `main` (`2b5e5c7`) + Priority 1 (Redis Fail-Closed Auth) + Priority 2 (`JOB_RUNNER_MODE`) + Priority 3 (Neon & Vercel Blob Adapters)  
**Scope:** Code-level storage and database abstractions enabling persistent, strict-₹0 staging migration off Railway's expiring 30-day trial without breaking local Docker Compose (`postgres:16` + `redis:7` + `minio` + `arq`) or mutating cloud resources.

---

## 1. Proposed Staging Persistence Architecture

All business logic (`modules/ingestion/pipeline.py`, `modules/analytics/`, forecasting, optimization, authentication, demo workspaces) remains 100% provider-agnostic through configuration-selected adapters:

```text
FastAPI / Serverless Worker Runtime (JOB_RUNNER_MODE=arq | vercel_queue)
  ├── Database Layer (app/core/database.py)
  │     ├── Local / Container Dev: PostgreSQL 16 (cloudpulse_app) + QueuePool
  │     └── Persistent Staging:    Neon Postgres Free (-pooler PgBouncer transaction pool)
  │                                  • prepare_asyncpg_connection(): statement_cache_size=0, ssl=require
  │                                  • DB_USE_NULL_POOL=true (recommended for serverless)
  │                                  • SET LOCAL RLS ('app.current_tenant_id', org_id, true)
  │
  ├── Migration & DDL Layer (alembic/env.py, core/bootstrap_roles.py)
  │     ├── Direct Endpoint Required: MIGRATION_DATABASE_URL (without '-pooler')
  │     └── NullPool + normalized asyncpg TLS params
  │
  ├── Object Storage Layer (app/core/storage.py)
  │     ├── STORAGE_BACKEND=s3 (Default): MinIO locally; S3/R2 in production containers
  │     └── STORAGE_BACKEND=vercel_blob: VercelBlobStorageBackend (vercel-blob==0.6.4)
  │                                        • access="private" strictly enforced (never public)
  │                                        • Streaming upload/download (O(chunk) memory)
  │                                        • Presigned URLs fail closed (HTTP 501; see §5)
  │
  └── Redis Layer (app/core/redis.py, dependencies/auth.py)
        ├── Local / Container Dev: Redis 7 (redis://redis:6379/0)
        └── Persistent Staging:    Upstash Redis Free (rediss://) with 503 fail-closed auth check
```

---

## 2. Database Connection Strategy: Runtime Pooled vs Direct Migration

Neon Free provisions two distinct hostnames for every database branch:

| Connection Path | Env Variable | Hostname Pattern | Engine Pooling | Asyncpg Prepared Statement Cache | Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Runtime (App / Worker)** | `DATABASE_URL` | `ep-...-pooler.<region>.aws.neon.tech` | `NullPool` (`DB_USE_NULL_POOL=true` on serverless) or `QueuePool` (`pool_recycle=300`) | **Automatically disabled** (`statement_cache_size=0`) when `-pooler` appears in host (or via `DB_STATEMENT_CACHE_SIZE`) | High-concurrency API queries & workers running least-privilege `cloudpulse_app` |
| **Migrations / Bootstrap / Backups** | `MIGRATION_DATABASE_URL` | `ep-...<region>.aws.neon.tech` (**direct, no `-pooler`**) | `NullPool` (`alembic/env.py`) | Standard direct session | Alembic DDL locks, role creation (`bootstrap_roles.py`), `pg_dump` backups |

### Solved `asyncpg` + Neon Compatibility Issues (`backend/app/core/database.py`)
1. **PgBouncer Prepared Statement Collision:** Transaction-mode pooling multiplexes physical PostgreSQL backend connections across clients; `asyncpg`'s default `statement_cache_size=1024` causes `DuplicatePreparedStatementError` / `InvalidSqlStatementNameError`. `prepare_asyncpg_connection()` detects `-pooler` hostnames automatically (and honors explicit `DB_STATEMENT_CACHE_SIZE`) and injects `connect_args={"statement_cache_size": 0}`.
2. **Libpq Query Parameter Translation (`?sslmode=require&channel_binding=require`):** Neon dashboard URLs include `sslmode` and `channel_binding` query parameters, which SQLAlchemy's `asyncpg` dialect would otherwise forward verbatim to `asyncpg.connect()`, raising `TypeError`. `prepare_asyncpg_connection()` pops `sslmode` -> `connect_args["ssl"]`, pops `channel_binding`, and preserves TLS enforcement across runtime, `alembic/env.py`, and `bootstrap_roles.py`.
3. **Validation Guard (`backend/app/core/config.py`):** In `staging` and `production` environments, `Settings` fails startup fast if `MIGRATION_DATABASE_URL` targets a `-pooler` hostname.

---

## 3. PostgreSQL Row-Level Security & Tenant Isolation Guarantees

All 19 tenant-scoped PostgreSQL tables enforce both `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY`.

- **`cloudpulse_app` Runtime Role (`NOSUPERUSER`, `NOBYPASSRLS`):** Runtime queries never connect as owner (`neondb_owner` / `cloudpulse_owner`).
- **Transaction-Local Tenant Binding:** [`set_tenant_context`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/database.py) runs `SELECT set_config('app.current_tenant_id', :org_id, true)` (`is_local=true`). PostgreSQL discards transaction-local GUCs immediately upon `COMMIT` or `ROLLBACK` before PgBouncer can reassign the backend connection to another tenant or request.
- **Verified Session Boundaries:** Local PostgreSQL 16 tests confirm that reusing the exact same physical connection with `statement_cache_size=0` leaves zero residual tenant context on subsequent transactions, and [`worker_db_session`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/database.py) commits/rolls back cleanly across background ingestion jobs.

---

## 4. Object Storage Adapter Architecture (`VercelBlobStorageBackend`)

[`backend/app/core/storage.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/storage.py) preserves [`S3StorageBackend`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/storage.py) (MinIO/S3/R2) and [`LocalFilesystemStorageBackend`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/storage.py) while adding [`VercelBlobStorageBackend`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/storage.py) backed by **`vercel-blob==0.6.4`** (`vercel.blob.sync`):

- **Strict Private Store Only:** `blob_access` is validated as `Literal["private"]` and enforced at both config validation and constructor runtime. Public store fallback is forbidden.
- **Tenant Prefix & Key Hygiene (`validate_org_key`):** Rejects backslashes, ASCII control characters, `.`/`..` traversal segments, empty segments, non-UUID org prefixes, and cross-tenant keys across all three backends and inside DuckDB ([`duckdb_service.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/analytics/duckdb_service.py)).
- **Bounded-Memory Streaming:**
  - `upload_from_path`: streams directly from opened file handle (`put_blob(..., content_length=size, allow_overwrite=True)`) returning `vercel-blob://{pathname}`.
  - `download_to_path`: streams chunks (`stream_blob(..., access="private")`) into a `.part` temp file in `dest_path.parent` and atomically replaces `dest_path` on completion (deleting `.part` on error). DuckDB analytics (`duckdb_service.query_parquet_summary`) consumes `vercel-blob://` URIs transparently without Vercel Blob SDK imports.
- **Error Mapping, Retries & Secret Redaction:**
  - `BlobNotFoundError` -> `ObjectNotFoundError`.
  - Transient `BlobServiceRateLimited`, `BlobServiceNotAvailable`, `BlobStreamError`, `TimeoutError` -> bounded retries (`blob_max_retries`, default `2`), then `StorageProviderError`.
  - Permanent auth/store suspension errors (`BlobCredentialsError`, `BlobStoreSuspendedError`, `BlobStoreNotFoundError`, `BlobAccessError`) -> fail immediately with `StorageProviderError`; logs omit tokens, credentials, and signed URLs.
  - `check_ready()` performs an authenticated `head_blob` on a deterministic nil-UUID sentinel (`BlobNotFoundError` = store authenticated & reachable via a **Simple Operation**, avoiding `LIST` quota burn).

### Presigned Browser Upload Limitation & Safe Alternatives

Verified directly from `vercel-blob==0.6.4` and official Vercel Blob documentation:
- The Python `vercel-blob` SDK supports server-side `put_blob`, `stream_blob`, `head_blob`, `copy_blob`, `delete_blob`, `query_blobs`, and `multipart_upload_blob`, **but does NOT provide presigned PUT/GET URL generation or `generateClientTokenFromReadWriteToken`**.
- Issuing raw unauthenticated browser upload URLs or public download URLs would expose `BLOB_READ_WRITE_TOKEN` or violate tenant privacy.
- **Safe Behaviour Implemented:** `VercelBlobStorageBackend.generate_presigned_put_url()` and `generate_presigned_get_url()` raise `StorageOperationNotSupportedError`, and `POST /api/v1/ingestion/uploads/presign` maps this to controlled **`HTTP 501 PRESIGNED_URL_UNSUPPORTED`** without leaking tokens.
- **Documented Future Alternatives (If Switching Browser Staging Uploads to Vercel Blob):**
  1. **Next.js BFF Client-Token Flow (Recommended):** Add a Next.js Route Handler calling JS `@vercel/blob/client` `handleUpload` / `generateClientTokenFromReadWriteToken` gated by CLOUDPULSE's authenticated BFF session + RBAC (`uploads:create`) and scoped strictly to `orgs/{org_id}/staging/{upload_id}/{filename}`.
  2. **Authenticated Backend Proxy Upload (<= 4.5 MB):** Add a server-side multipart upload endpoint calling `storage.upload_from_path(...)`, noting Vercel Functions cap request bodies at **`4.5 MB`**.

---

## 5. Configuration Reference (Local vs Persistent Staging Placeholders)

### Local Development (Unchanged Default in `.env.example`)
- `STORAGE_BACKEND=s3` (MinIO `http://minio:9000` / `http://localhost:9000`)
- `JOB_RUNNER_MODE=arq` (Redis `redis://redis:6379/0`)
- `DATABASE_URL` & `MIGRATION_DATABASE_URL` targeting Docker PostgreSQL 16.

### Persistent Zero-Cost Staging Placeholders (`.env.production.example` — Supply Secrets via Platform Managers Only)

```env
ENVIRONMENT=staging
DATABASE_URL=postgresql+asyncpg://cloudpulse_app:REPLACE_STRONG_APP_PASSWORD@ep-xxx-pooler.region.aws.neon.tech/neondb?sslmode=require
MIGRATION_DATABASE_URL=postgresql+asyncpg://neondb_owner:REPLACE_STRONG_OWNER_PASSWORD@ep-xxx.region.aws.neon.tech/neondb?sslmode=require
DB_USE_NULL_POOL=true
RUN_MIGRATIONS_ON_STARTUP=false

REDIS_URL=rediss://default:REPLACE_STRONG_REDIS_PASSWORD@example.upstash.io:6379

JOB_RUNNER_MODE=vercel_queue
VERCEL_QUEUE_TOPIC=billing-imports
VERCEL_QUEUE_MAX_ATTEMPTS=3
VERCEL_QUEUE_RETRY_AFTER_SECONDS=30

STORAGE_BACKEND=vercel_blob
BLOB_ACCESS=private
BLOB_READ_WRITE_TOKEN=vercel_blob_rw_REPLACE_PRIVATE_STORE_TOKEN
```

*(Never commit real tokens, passwords, or DSNs to `.env`, `.env.example`, or `.env.production.example`.)*

---

## 6. Free-Tier Quotas, Operational Risks & Backup Strategy

| Service | Verified Free-Tier Allowance (Zero Card) | Operational / Cold-Start Behavior | Exceeding Limit Behavior |
| :--- | :--- | :--- | :--- |
| **Neon PostgreSQL Free** | `1 GB` Postgres storage per project (`20 GB` total); `100 CU-hours/mo`; autoscales up to `2 CU / 8 GB RAM` | Compute scales to zero after **5 min inactivity** (`<1s` cold wake on first query) | Suspends compute cleanly until cycle reset; never auto-bills |
| **Vercel Blob Hobby** | `1 GB` avg storage; `10 GB/mo` transfer; `10,000` Simple ops (`GET`/`HEAD`); `2,000` Advanced ops (`PUT`/`COPY`/`LIST`) | Global private store behind authenticated bearer/OIDC requests | Blocks Blob requests until 30-day window resets; never auto-bills |
| **Upstash Redis Free** | `500,000` commands/mo; `250 MB`; `10 GB/mo` transfer; native TLS `rediss://` | Low-latency push + auth revocation cache | Hard returns `ERR max requests limit exceeded` -> CLOUDPULSE auth returns **HTTP 503** fail-closed |
| **Vercel Hobby Compute & Queues** | `2 GB` RAM / `1 vCPU`; `300s` maxDuration; `4` Active CPU-hrs/mo; `1M` invocations; `1M` Queue ops (`Public Beta`) | Rolling 30-day CPU window; non-commercial terms strictly | Pauses deployment (`503 DEPLOYMENT_PAUSED`); never auto-bills |

### Backup & Restore Strategy (`scripts/backup_and_restore.sh`)
- Standard local Docker drill executes `pg_dump -Fc` -> isolated `cloudpulse_restore_verify` database -> verifies row counts, `19` `FORCE RLS` tables, and `alembic_version`, then drops the temporary restore DB.
- Supports optional `SOURCE_DATABASE_URL` for Neon direct connections (`postgresql+asyncpg://` converted cleanly to libpq `postgresql://`) and **hard-fails with exit code `1`** if `-pooler` is detected in `SOURCE_DATABASE_URL`, preventing invalid multi-statement snapshot exports through PgBouncer.

---

## 7. Explicit Verification Boundary Matrix

| Capability | Classification | Evidence / Notes |
| :--- | :--- | :--- |
| Neon URL normalization (`sslmode`, `channel_binding`, `-pooler` -> `statement_cache_size=0`), `NullPool` toggle, & startup guards | **Implemented and tested locally** | [database.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/database.py), [config.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/config.py), [`test_persistent_staging.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/tests/test_persistent_staging.py) |
| Transaction-scoped `SET LOCAL` RLS across shared connection reuse & Alembic direct `MIGRATION_DATABASE_URL` isolation | **Implemented and tested locally** | Verified against Docker PostgreSQL 16 + `cloudpulse_app` (`54/54` backend tests passing) |
| `VercelBlobStorageBackend` (`vercel-blob==0.6.4`), streaming `upload_from_path`/`download_to_path`, DuckDB `vercel-blob://`, key isolation, retries & `HTTP 501` presign refusal | **Implemented and tested locally (mocked Blob HTTP SDK)** | Verified via unit/integration tests with mocked `vercel.blob.sync`; `S3StorageBackend` + MinIO unchanged |
| Backup & isolated restore drill (`1.1M` dump, `19` FORCE RLS tables) + `-pooler` rejection | **Implemented and tested locally** | `./scripts/backup_and_restore.sh` against Docker Postgres 16 |
| Neon PgBouncer transaction pooling, `statement_cache_size=0` requirement, 5-min scale-to-zero, Vercel Blob Hobby quotas & Python SDK signatures | **Verified through official documentation & SDK inspection** | Verified against `neon.com` docs, `vercel.com` docs, and `vercel-blob==0.6.4` wheel source |
| Live Neon branch migrations (`bootstrap_roles.py` under `neondb_owner` permissions), Neon TLS cold starts, live private Vercel Blob store transfer, live Upstash Redis TLS, & browser upload proxy/client-token flow | **Not tested against a live provider** | Zero external accounts, databases, stores, or deployments were touched |
| Provisioning Neon Free DB + private Vercel Blob store + Upstash Redis Free + Next.js `@vercel/blob/client` upload flow (if browser uploads move off S3) | **Requires a future deployment or account action** | Deferred until authorized staging deployment step |
