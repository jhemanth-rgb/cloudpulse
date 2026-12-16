# CLOUDPULSE Deployment Guide

CLOUDPULSE supports two verified deployment topologies: **Local Docker Compose** (development/full container workers) and **Zero-Cost Vercel Hobby Preview** (serverless full-stack with Neon, Upstash, and Private Vercel Blob).

---

## 1. Local Docker Compose Deployment

### Requirements
- Docker & Docker Compose v2+
- Ports available: `3000` (Frontend), `8000` (Backend), `5432` (Postgres), `6379` (Redis), `9000`/`9001` (MinIO)

### Commands
```bash
cp .env.example .env
docker compose up -d --build
./scripts/verify_stack.sh
```

In local mode:
- `ENVIRONMENT=development`
- `STORAGE_BACKEND=s3` (MinIO bucket `cloudpulse-billing`)
- `JOB_RUNNER_MODE=arq` (`cloudpulse-worker` consumes Redis ARQ jobs)
- `RUN_MIGRATIONS_ON_STARTUP=true`

---

## 2. Zero-Cost Cloud Deployment (Vercel Hobby + Neon + Upstash)

### Infrastructure Topology (Free Tiers Only)
1. **Neon PostgreSQL Free (`aws-us-east-1`, PG 16.16):**
   - `DATABASE_URL`: **Pooled** `-pooler` TLS connection using dedicated non-owner runtime role `cloudpulse_app` (`NOBYPASSRLS`).
   - `MIGRATION_DATABASE_URL`: **Direct** (non-pooled) TLS connection used only for manual migrations.
   - `DB_USE_NULL_POOL=true`, `RUN_MIGRATIONS_ON_STARTUP=false`.
2. **Upstash Redis Free (`us-east-1`, TLS 1.3):**
   - `REDIS_URL`: Must start with `rediss://` and include auth password.
   - `effective_redis_health_check_interval` automatically resolves to `0` under `db_durable`/`vercel_queue` so idle lambdas never waste quota.
3. **Private Vercel Blob (`iad1`):**
   - `STORAGE_BACKEND=vercel_blob`, `BLOB_ACCESS=private`.
   - Store connected to **Preview** and **Development** (`BLOB_READ_WRITE_TOKEN`, `BLOB_STORE_ID`, `BLOB_WEBHOOK_PUBLIC_KEY`).
4. **Vercel Services (`vercel.json`):**
   - Top-level `framework: "services"`, `rootDirectory: null`.
   - `frontend` service (`root: "frontend"`, Next.js) with `BACKEND_INTERNAL_URL` service binding to `backend`.
   - `backend` service (`root: "backend"`, FastAPI, `entrypoint: "app.main:app"`, `maxDuration: 300`).
   - `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` enabled for the `317.0 MB` Python analytical dependency bundle (Polars, DuckDB, PyArrow, StatsForecast).
   - `JOB_RUNNER_MODE=db_durable` for reliable request-driven durable job processing on Hobby without push queue subscribers.
   - Daily Cron `0 2 * * *` -> `/api/v1/internal/ingestion/reconcile-stale` protected by 64-char `CRON_SECRET`.

### Controlled Database Migrations (Never Run Against Production Blindly)
1. Verify backup SHA-256 or create a Neon branch first (`neon branches create`).
2. Inspect pending migrations (`alembic history`, `alembic current`).
3. Execute explicitly via **direct non-pooled** `MIGRATION_DATABASE_URL`:
   ```bash
   MIGRATION_DATABASE_URL="<direct-non-pooled-owner-dsn>" alembic upgrade head
   ```
4. Re-verify `alembic_version`, `19` FORCE RLS tables, and `cloudpulse_app` `NOBYPASSRLS` grants.

### Backup & Recovery Procedure
1. **Database Backup:** Custom-format `pg_dump -Fc` over the direct non-pooled endpoint, verified with `sha256sum` and `pg_restore --list`.
2. **Restore Verification:** Restore into an empty branch/database with `cloudpulse_app` created beforehand (`NOBYPASSRLS`), verify `UPDATE`/`DELETE` revocation on `audit_logs`, and run parity queries (`alembic_version`, row counts, decimal sums, FORCE RLS count).
3. **Recovery Assets Preserved:** Verified local dump (`cloudpulse-20261215T171420Z.dump`) and original Railway source services remain untouched as fallback recovery points.
