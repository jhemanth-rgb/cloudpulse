# CLOUDPULSE — Production Deployment & Operations Runbook

**Document Status:** Stage 9 Release Hardening Deliverable  
**Target Topology:** Vercel (Next.js Frontend) + Railway (FastAPI API + ARQ Worker) + Managed PostgreSQL 16 + Managed Redis 7 + S3/R2 Object Storage  
**Scope:** Configuration, security, migration, reliability, and backup/restore procedures prior to initial live deployment.

---

## 1. Mandatory vs. Optional Production Services

| Service | Requirement | Purpose |
| :--- | :--- | :--- |
| **PostgreSQL 16** | **Mandatory** | Primary relational + monthly partitioned FOCUS datastore with `ENABLE`/`FORCE ROW LEVEL SECURITY`. |
| **Redis 7** | **Mandatory** | ARQ background queue, JWT `jti` revocation store, sliding-window rate limiters, short-lived analytics cache. |
| **S3-Compatible Object Storage (AWS S3 / Cloudflare R2)** | **Mandatory** | Staging raw billing uploads, persistent audit-retained raw artifacts, and Snappy-compressed canonical Parquet snapshots. |
| **FastAPI API (`infrastructure/railway/api.toml`)** | **Mandatory** | Versioned `/api/v1` REST backend, RBAC, tenant RLS transaction binder, and readiness probes (`/ready`). |
| **ARQ Worker (`infrastructure/railway/worker.toml`)** | **Mandatory** | Asynchronous `UPLOAD → VALIDATE → PARSE → NORMALIZE → DEDUPLICATE → STORE → AGGREGATE` pipeline. |
| **Next.js App (`frontend/vercel.json`)** | **Mandatory** | Dark-slate UI hosted on Vercel with edge security headers. |
| **Telemetry / External Log Drain** | Recommended | Structured JSON logs (`stdout`) ingested to Datadog / BetterStack / Grafana Loki using `request_id` correlation. |

---

## 2. Environment & Secret Configuration

Start from [.env.production.example](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/.env.production.example).

1. **Generate Secrets:**
   ```bash
   # >= 64-char JWT secret
   openssl rand -hex 32
   # 256-bit base64 Master KEK for AES-256-GCM credential envelopes
   python3 -c "import os, base64; print(base64.b64encode(os.urandom(32)).decode())"
   ```
2. **Fail-Fast Guards Active in Code ([config.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/config.py)):**
   When `ENVIRONMENT=production` (or `staging`), startup **fails immediately** if any of the following are detected:
   - Development `JWT_SECRET_KEY`, `MASTER_KEK_B64`, `DATABASE_URL` (`dev_app_change_me`), `MIGRATION_DATABASE_URL` (`dev_owner_change_me`), or MinIO dev keys (`minioadmin`).
   - `STORAGE_BACKEND=local`.
   - Wildcard `*`, `localhost`/`127.0.0.1`, or plaintext `http://` in `CORS_ORIGINS` or `S3_PUBLIC_ENDPOINT_URL`.
3. **Database Least-Privilege Roles:**
   - Execute [init-roles.sql](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/infrastructure/postgres/init-roles.sql) with a **strong production password** for `cloudpulse_app` (`NOSUPERUSER NOBYPASSRLS`).
   - Assign `MIGRATION_DATABASE_URL` (owner role) ONLY to CI / release migration jobs.
   - Assign `DATABASE_URL` (`cloudpulse_app` role) to API and Worker runtime containers (`RUN_MIGRATIONS_ON_STARTUP=false`).

---

## 3. Managed Service Provisioning Checklist

### Managed PostgreSQL 16
- Enforce `sslmode=require` (or `ssl=require` for `asyncpg`).
- Enable automated daily PITR backups (`>= 7` days retention).
- Verify non-superuser runtime isolation after initial migration:
  ```sql
  SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'cloudpulse_app'; -- must be f, f
  ```

### Managed Redis 7
- Use TLS (`rediss://...`). Configure eviction policy `noeviction` (mandatory for ARQ queues & `revoked_jti` keys so queued jobs and revoked JWTs are never dropped under memory pressure).
- **Failure behavior:**
  - `/ready` returns `503` (`"redis": "unreachable"`) if Redis is unreachable.
  - Rate limiters log a warning and degrade non-fatally to keep valid reads available; auth logout `JTI` revocation and ARQ queueing require live Redis (`POST /ingestion/uploads/complete` marks jobs `failed` cleanly with `503 QUEUE_UNAVAILABLE` if enqueueing fails rather than leaving orphan `queued` jobs).

### Production Object Storage (AWS S3 / Cloudflare R2)
- Enable bucket default encryption (SSE-S3 or SSE-KMS) and block all public bucket ACLs.
- Configure bucket CORS strictly to the production HTTPS frontend origin (`https://your-domain.com`), allowing only `PUT` & `GET` with `Content-Type` header.
- Recommended bucket lifecycle rules:
  - Expire `orgs/*/staging/*` after `1` day (aborted/orphaned temporary uploads).
  - Transition `orgs/*/raw/*` to Infrequent Access after `90` days if retention policy permits.

---

## 4. Deployment Sequence

### Step 1: Run Database Migrations (Before Deploying API/Worker Traffic)
```bash
MIGRATION_DATABASE_URL="..." DATABASE_URL="..." Environment="production" \
  alembic upgrade head
```

### Step 2: Deploy Backend API & ARQ Worker on Railway
1. Connect GitHub repository to two Railway services backed by [api.toml](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/infrastructure/railway/api.toml) and [worker.toml](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/infrastructure/railway/worker.toml).
2. Configure all production secrets from `.env.production.example` in Railway service variables (shared Postgres, Redis, S3, `JWT_SECRET_KEY`, `MASTER_KEK_B64`, `CORS_ORIGINS=["https://app.yourdomain.com"]`).
3. Verify healthcheck passes (`GET https://api.yourdomain.com/ready` -> `200 OK` with `postgres: ok`, `redis: ok`, `storage: ok`).
4. Note: OpenAPI docs (`/docs`, `/redoc`, `/openapi.json`) are automatically disabled when `ENVIRONMENT=production`.

### Step 3: Optionally Seed Demo Workspaces
If exposing **Explore Demo** publicly:
```bash
railway run python -m app.modules.demo.seeder
```
Demo sessions are strictly read-only (`30m` TTL, zero refresh tokens, isolated via PostgreSQL RLS and `demo_list_workspaces()`).

### Step 4: Deploy Frontend on Vercel
1. Set Vercel Root Directory to `frontend/`. Config is defined in [vercel.json](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/vercel.json).
2. Set production environment variable:
   - `NEXT_PUBLIC_API_URL=https://api.yourdomain.com`
3. Deploy via `vercel --prod` or Git integration and confirm custom domain TLS certificate active.

---

## 5. Backup, Restore & Incident Recovery

Run and test automated PostgreSQL backup + isolated verification regularly via [backup_and_restore.sh](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/scripts/backup_and_restore.sh):
```bash
./scripts/backup_and_restore.sh
```
This creates a compressed custom-format dump (`pg_dump -Fc`) + SHA-256 checksum, restores into an isolated temporary database (`cloudpulse_restore_verify`), verifies `organizations`, `users`, `canonical_cost_records`, `FORCE ROW LEVEL SECURITY` table counts, and `alembic_version`, then drops the temporary verification database without touching production data or Docker volumes.
