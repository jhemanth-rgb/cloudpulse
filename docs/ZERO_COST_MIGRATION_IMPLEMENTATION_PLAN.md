# CLOUDPULSE — Zero-Cost Migration & Implementation Plan

**Date:** December 15, 2026  
**Baseline:** Branch `main` (`2b5e5c7`) + uncommitted Priorities 1–4 local foundations  
**Status:** **PLANNING ONLY** — zero code edits, zero cloud account creation, zero external provisioning, zero data migration, zero deployments, and zero Railway deletions executed in this phase.  
**Eligibility Constraint:** Strictly **₹0.00 / $0.00 spending, no payment cards, no billing activation**, and **non-commercial portfolio / recruiter-demonstration use ONLY** (Vercel Hobby prohibits commercial SaaS).

---

## 1. Current Architecture

CLOUDPULSE currently runs two distinct environments locally and on partial staging:

- **Local Development Stack (`docker-compose.yml`, Fully Verified):**
  - **Frontend + BFF:** Next.js (`frontend/`, port `3000`) proxying browser requests through `/api/bff/[...path]` with `HttpOnly`, `SameSite=Lax` cookies and double-submit CSRF validation.
  - **Backend API:** FastAPI (`backend/app/main.py`, `Python 3.12`, port `8000`) serving `/api/v1/*`, `/health`, and `/ready`.
  - **Background Worker:** Persistent ARQ daemon (`arq app.worker.main.WorkerSettings`) executing `run_ingestion_job(...)` (`UPLOAD → VALIDATE → PARSE → NORMALIZE → DEDUPLICATE → STORE → AGGREGATE`).
  - **Database:** PostgreSQL 16 (`cloudpulse_owner` for Alembic + `cloudpulse_app` `NOBYPASSRLS` with `ENABLE`/`FORCE ROW LEVEL SECURITY` on `19` tenant-scoped tables and monthly partitions through `2029-12` + default partition).
  - **Redis:** Redis 7 (`redis://redis:6379/0`) for ARQ queue, JWT `jti` revocation (`AUTH_REVOCATION_UNAVAILABLE` `503` fail-closed), and Lua fixed-window rate limits.
  - **Object Storage:** MinIO (`STORAGE_BACKEND=s3`) with direct browser `PUT` presigned URLs.
- **Current Partial Staging State:**
  - **Vercel Frontend (`https://cloudpulse-staging.vercel.app`):** Live shell on Vercel Hobby (`$0/mo`), currently disconnected from a live cloud backend.
  - **Railway Staging (`cloudpulse-staging`, Trial `2026-12-08 → 2026-12-15`, `95.8%` elapsed):** Contains Postgres (`postgres-ssl:18`), plaintext Redis (`redis:8.2` without TLS on public proxy), and S3 bucket (`cloudpulse-billing-staging`). Workspace holds `0` remaining compute slots and exceeds permanent Railway Free limits (`1` project / `3` services) once the 30-day Trial expires.
- **Already Implemented Local Migration Foundations (Priorities 1–4):**
  - Priority 1: Fail-closed Redis JWT revocation checks (`503`) preserving `401` distinction and rate-limiter resilience.
  - Priority 2: Provider switch `JOB_RUNNER_MODE=arq|vercel_queue` with `BillingImportDispatchPayload`, `execute_billing_import_job()`, and `handle_vercel_billing_import` (`vercel-queue==0.11.4`).
  - Priority 3: `prepare_asyncpg_connection()` (`?sslmode=require` & `?channel_binding=require` cleanup, auto `statement_cache_size=0` on `-pooler`, `DB_USE_NULL_POOL`) and private `VercelBlobStorageBackend` (`vercel-blob==0.6.4`), returning `HTTP 501 PRESIGNED_URL_UNSUPPORTED` on `/uploads/presign`.

---

## 2. Target Architecture (`₹0` Non-Commercial Recruiter Demo)

```text
Browser (HTTPS)
  │
  ├──(1) UI + Authenticated & Demo API ──► Existing Vercel Hobby Frontend & BFF (/api/bff/[...path])
  │                                           • HttpOnly cookies (cp_access, cp_refresh) + CSRF
  │                                           • Calls separate Backend Project via BACKEND_INTERNAL_URL
  │
  ├──(2) Browser Billing Upload ───────────► Next.js Client-Upload BFF Route (PLANNED CODE CHANGE)
  │      (direct, bypasses 4.5 MB API cap)     • Issues scoped @vercel/blob/client short-lived token
  │                                            • Writes directly to Private Vercel Blob Store
  │                                                    │
  ▼                                                    ▼
Vercel Hobby Backend Project (Large Functions Beta, 2 GB / 300s)
  ├── FastAPI Entrypoint (/api/v1/*, /health, /ready)
  │     ├── Auth Revocation & Rate Limits ──► Upstash Redis Free (rediss:// TLS, 500k cmds/mo)
  │     ├── Relational Queries & RLS ───────► Neon Free (-pooler PgBouncer, NullPool, cache=0)
  │     └── Enqueue Job ────────────────────► Vercel Queues (JOB_RUNNER_MODE=vercel_queue, 1M ops/mo)
  │                                                    │
  └── Push Queue Subscriber (vercel_subscriber.py) ◀───┘
        ├── Validates BillingImportDispatchPayload & reads Private Vercel Blob (stream_blob)
        ├── Normalizes via Polars / writes Parquet back to Private Vercel Blob (put_blob)
        └── Commits rows & snapshot via Neon -pooler under SET LOCAL FORCE RLS
```

---

## 3. Component-by-Component Migration Summary

| Component | From (Current) | To (Target Zero-Cost) | Compatibility Status | Major Blocker / Action Needed |
| :--- | :--- | :--- | :--- | :--- |
| **PostgreSQL** | Railway Trial Postgres (`postgres-ssl:18`) | **Neon Free** (`1 GB`, `100 CU-hr/mo`, 5m scale-to-zero) | Pooling & `asyncpg` code ready (Priority 3) | Must provision `cloudpulse_app` via SQL (NOT Neon Console UI which grants `BYPASSRLS`); migrate & reconcile data. |
| **Redis** | Railway Trial Redis (`redis:8.2`, no TLS) | **Upstash Free** (`rediss://`, `500k` cmds/mo, `10k` conns) | Revocation (`503`) & Lua `EVAL` compatible | Replace blocking `KEYS` in `pipeline.py:475`; verify global `_redis_client` event-loop safety on serverless cold/warm reuse. |
| **Object Storage** | Railway S3 Bucket (`cloudpulse-billing-staging`) | **Vercel Blob Hobby** (`1 GB`, `10k` Simple / `2k` Adv ops) | Server adapter `vercel_blob` built (`HTTP 501` presign) | **Critical blocker:** Browser `PUT` presigned flow broken until Next.js `@vercel/blob/client` token route OR `<= 4.5 MB` backend proxy is implemented. |
| **Backend API** | Docker `uvicorn` (`1.74 GB` img / `825.28 MiB` runtime) | **Vercel Large Functions Beta** (`2 GB RAM`, `300s`) | Fails `500 MB` Python GA limit by `~365 MB` | **Critical unverified gate:** Must test whether Vercel **Hobby** permits `5 GB` Large Functions without Pro team settings (`vercel.json` + entrypoint syntax fixes required). |
| **Worker / Jobs** | Continuous `arq` worker (`WorkerSettings`) | **Vercel Queues Beta** (`vercel-queue==0.11.4`, `1M` ops) | Dispatcher + subscriber built (Priority 2) | **Gap:** Add secret-protected stale-job reconciliation endpoint + `1x/day` Hobby cron; test live push delivery. |

---

## 4. Required Code Changes Before Target Cutover *(To Implement Only When Approved)*

Inspecting the live repository reveals **six specific code/config changes** still required before deploying this target stack:

1. **Browser Upload Flow for Private Vercel Blob (`frontend` + `backend`):**
   - Currently `frontend/src/app/imports/page.tsx` invokes `/api/v1/ingestion/uploads/presign` and `fetch(presign.upload_url, { method: "PUT" })`, which fails with `501 PRESIGNED_URL_UNSUPPORTED` when `STORAGE_BACKEND=vercel_blob`.
   - **Recommended change:** Add an authenticated Next.js App Router endpoint (`/api/bff/v1/ingestion/blob-upload`) using JS `@vercel/blob/client` (`handleUpload` + `generateClientTokenFromReadWriteToken`), verifying the visitor's session & `uploads:create` permission against FastAPI first and pinning the allowed pathname strictly to `orgs/{org_id}/staging/{upload_id}/{safe_name}` + allowed MIME types + `maximumSizeInBytes`.
   - **Alternative (`<= 4.5 MB` uploads only):** Add `POST /api/v1/ingestion/uploads/direct` in FastAPI streaming multipart bytes directly to `storage.upload_from_path(...)` within Vercel's `4.5 MB` request body limit.
2. **Backend `vercel.json` & `[tool.vercel]` Entrypoint Alignment (`backend/vercel.json`, `backend/pyproject.toml`):**
   - Create `backend/vercel.json` targeting the FastAPI Python entrypoint (`maxDuration: 300`, `"excludeFiles": "tests/**"`).
   - Verify exact `[tool.vercel]` entrypoint notation expected by Vercel CLI (`entrypoint = "app/main.py"` vs `"app.main:app"`) during staging dry-run.
3. **Replace Blocking `redis.keys(...)` & Harden Serverless Event-Loop Redis Client (`backend/app/modules/ingestion/pipeline.py`, `backend/app/core/redis.py`):**
   - `pipeline.py:475` currently calls `await redis.keys(f"cp:v1:org:{organization_id}:*")`. Replace with cursor-based `scan_iter(match=..., count=100)` (or remove until read-through Redis caching is introduced) so Upstash command quotas are never burned by `KEYS`.
   - In `core/redis.py`, bind client instances per active `asyncio` running loop (or validate loop open state before returning `_redis_client`) and disable idle background `health_check_interval` pings on serverless invocations to prevent Upstash socket/loop mismatches and wasted commands.
4. **Orphaned Job Reconciliation Endpoint & Daily Cron (`backend/app/modules/ingestion/`):**
   - Add an internal `POST /api/v1/internal/ingestion/reconcile-stale` route guarded by a dedicated `INTERNAL_CRON_SECRET` (`hmac.compare_digest`), marking `BillingImportJob` rows stuck in `queued`/`processing` for `> 10` minutes as `failed` (or safely re-dispatching up to retry limit), scheduled via **1** Hobby Vercel Cron (`0 2 * * *`).
5. **BFF Cross-Project Upstream Error Handling (`frontend/src/app/api/bff/[...path]/route.ts`):**
   - Configure `BACKEND_INTERNAL_URL` pointing to the Vercel Backend Project deployment URL and gracefully map `503 DEPLOYMENT_PAUSED` / timeout responses so UI displays clean maintenance/rate-limit banners rather than unhandled JSON parse errors.
6. **Direct-URL S3-to-Blob Data Migration Script (`scripts/`):**
   - Add a one-off script copying any active `raw_billing_files` and canonical `.parquet` artifacts (`s3://` -> `vercel-blob://`) and updating DB `raw_billing_files.storage_uri` / `billing_import_jobs.canonical_parquet_uri` atomically without deleting Railway S3.

---

## 5. Database Migration Plan (Railway PostgreSQL -> Neon Free)

### 5.1 Pre-Migration Verification
- **Extensions & Functions Audit:** `20261210_0001_stage3_core_foundation.py` executes `CREATE EXTENSION IF NOT EXISTS "pgcrypto"`, `auth_get_user_memberships(UUID)` (`SECURITY DEFINER`), and `20261210_0006_stage8_demo_isolation.py` adds `demo_list_workspaces()` (`SECURITY DEFINER`). Verified via Neon docs: `pgcrypto`, `SECURITY DEFINER`, monthly `RANGE` partitions (`2024`–`2029_12` + `default`), and `ENABLE`/`FORCE ROW LEVEL SECURITY` are fully supported.
- **Role Security Rule (CRITICAL):** Neon's default `neondb_owner` role is not `SUPERUSER`, and **roles created via Neon Console UI automatically receive `BYPASSRLS` (`neon_superuser`)**, which breaks tenant isolation. Always create `cloudpulse_app` strictly via SQL / `bootstrap_roles.py --phase pre` (`NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS`).

### 5.2 Migration Execution Sequence
1. Provision a **Neon Free** project (`aws-us-east-1` or region co-located with Vercel Functions `iad1` to minimize latency). Record:
   - **Direct URL (`MIGRATION_DATABASE_URL`):** `postgresql+asyncpg://neondb_owner:<pw>@ep-xxx.region.aws.neon.tech/neondb?sslmode=require`
   - **Pooled URL (`DATABASE_URL`):** `postgresql+asyncpg://cloudpulse_app:<pw>@ep-xxx-pooler.region.aws.neon.tech/neondb?sslmode=require`
2. **Pre-Role Bootstrap & Clean Schema Migration:**
   ```bash
   MIGRATION_DATABASE_URL="<neon_direct_url>" DATABASE_URL="<neon_pooled_url>" \
     python -m app.core.bootstrap_roles --phase pre
   MIGRATION_DATABASE_URL="<neon_direct_url>" DATABASE_URL="<neon_pooled_url>" \
     alembic upgrade head
   MIGRATION_DATABASE_URL="<neon_direct_url>" DATABASE_URL="<neon_pooled_url>" \
     python -m app.core.bootstrap_roles --phase post
   ```
3. **Export & Transfer Staging Data (Preserving Railway untouched):**
   - Dump from Railway Postgres (non-pooled TCP proxy):
     ```bash
     SOURCE_DATABASE_URL="<railway_direct_url>" ./scripts/backup_and_restore.sh
     ```
   - Or run schema-verified `pg_dump --data-only --disable-triggers` -> restore strictly into Neon **direct** endpoint if retaining existing Railway organizations/records, otherwise run clean Alembic migrations + `python -m app.modules.demo.seeder` for fresh synthetic demo state.
4. **Post-Migration Verification Queries (Must ALL pass):**
   - `SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'cloudpulse_app';` -> **`f, f`**
   - `SELECT COUNT(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relrowsecurity AND c.relforcerowsecurity;` -> **`19`**
   - Cross-check `alembic_version` == `20261210_0007`, partitioned table `to_regclass('public.canonical_cost_records_2029_12')`, row counts across `organizations`, `users`, `billing_import_jobs`, `canonical_cost_records`, `budgets`, `forecast_runs`, `savings_ledger`, and exact `SUM(billed_cost_normalized)` / `SUM(effective_cost_normalized)` precision parity against Railway Postgres.
   - Verify runtime pooled query (`cloudpulse_app` on `-pooler`, `DB_USE_NULL_POOL=true`, `statement_cache_size=0`) across consecutive transactions leaks `0` rows without `set_tenant_context()`.

### 5.3 Database Rollback Strategy
- Railway PostgreSQL remains **read-only preserved and unmodified**. Reverting `DATABASE_URL` back to Railway restores previous state immediately; a Neon database branch (`neonctl` or console branch) provides instant point-in-time snapshot restore before applying schema or data updates.

---

## 6. Redis Migration Plan (Railway Redis -> Upstash Free TLS)

### 6.1 Complete Redis Command Inventory
Inspected across `backend/app/`:
1. `GET revoked_jti:<jti>` ([dependencies/auth.py:70](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/dependencies/auth.py#L70)) — O(1) read on every authenticated/demo request; fail-closed (`503 AUTH_REVOCATION_UNAVAILABLE`) on any `RedisError`.
2. `SETEX revoked_jti:<jti> <ttl> 1` ([modules/auth/service.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/auth/service.py)) — O(1) key write with automatic JWT remainder TTL expiry on logout.
3. Lua `EVAL` fixed-window counter (`INCR` + conditional `EXPIRE`) ([core/rate_limit.py:49-53](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/rate_limit.py#L49-L53)) — Verified supported on Upstash Free (billed as **`3` commands**: 1 `EVAL` + 2 internal Redis calls); fail-open with sanitized error category logging (`classify_redis_error`).
4. `PING` ([core/redis.py:48](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/redis.py#L48)) — Used by `/ready` probe (`1` command/probe).
5. `KEYS cp:v1:org:{org_id}:*` + `DEL` ([modules/ingestion/pipeline.py:475](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/pipeline.py#L475)) — **Replace with `scan_iter`** prior to production Upstash use.
6. ARQ (`ZADD`, `ZRANGEBYSCORE`, polling) — **Eliminated (`0` commands)** in `JOB_RUNNER_MODE=vercel_queue`.

### 6.2 Quota & Connection Sizing (`Upstash Free`: `500k` cmds/mo, `10k` conns, `10 MB` max req, `rediss://`)
- Per recruiter demo session (~20 API reads + 2 rate-limited calls + logout): `~20 + 6 + 1 = ~27` commands.
- Even **`1,000` recruiter demo sessions/month = `~27,000` commands (`5.4%` of `500,000` monthly cap)**, provided `ARQ` polling is disabled (`JOB_RUNNER_MODE=vercel_queue`) and `/ready` isn't polled externally every 5s!
- **TLS & Data Migration:** Use `rediss://default:<token>@<host>:<port>` directly. Ephemeral rate-limit counters do not migrate; active revoked `revoked_jti:*` keys simply clear out within JWT `15m` TTL window during cutover (or invalidate all existing sessions cleanly by rotating `JWT_SECRET_KEY` on cutover).

---

## 7. Object Storage Migration Plan (Railway S3 -> Private Vercel Blob Hobby)

- **Tenant Key Parity:** Preserve `orgs/{organization_id}/staging/{upload_id}/{filename}`, `orgs/{organization_id}/raw/{job_id}/{filename}`, and `orgs/{organization_id}/canonical/provider={provider}/billing_period={period}/job-{job_id}.parquet`.
- **Integrity & Validation Preserved:** `pipeline.py` still streams downloaded bytes locally via `storage.download_to_path()` (using `vercel.blob.sync.stream_blob(..., access="private")`), recomputes SHA-256 checksums, validates magic bytes/gzip expansion ratios/CSV formulas, writes normalized Parquet (`vercel-blob://{pathname}`), and queries via DuckDB (`duckdb_service.py` updated in Priority 3).
- **Quotas & Cost Trap Check (`Vercel Blob Hobby`):**
  - `1 GB` average storage, `10 GB/mo` transfer, **`10,000` Simple ops (`GET`/`HEAD`)**, **`2,000` Advanced ops (`PUT`/`COPY`/`LIST`)**.
  - Each billing upload consumes **`4` Advanced ops** (browser `PUT` + pipeline `copy_object` staging->raw + canonical Parquet `put_blob` + `delete_blob` doesn't count as Advanced? No, `delete` is Simple, so **`3` Advanced ops** per file import!) -> supports **`~650` new billing imports/month** cleanly inside `2,000` Advanced ops, while **Demo Workspaces MUST NOT repeatedly re-upload files** (seed canonical Postgres + existing Parquet artifacts once).
  - **Access Isolation:** `access="private"` strictly enforced; never leak `BLOB_READ_WRITE_TOKEN` or serve raw CDN URLs directly to unauthenticated browsers. Use BFF `@vercel/blob/client` scoped client token upload (Code Change #1).

---

## 8. FastAPI & Vercel Large Functions Deployment Plan

1. **Bundle Footprint Verification:** Current measured backend runtime is **`825.28 MiB`** (`77` prod packages = `824.64 MiB` + `0.64 MiB` `app/`), failing `500 MB` Python GA and requiring **Large Functions (`5 GB` Beta)** (`16.1%` used).
2. **Project Separation:** Keep `cloudpulse-staging` (`frontend/`) untouched cleanly as Frontend/BFF project; create a separate Vercel Hobby project (`Root Directory: backend`) for FastAPI + Queue Subscriber so neither project exceeds route limits or mixes Python/Node builds.
3. **Runtime Tuning (`maxDuration = 300`, `2 GB RAM`, Fluid Compute):**
   - `INGESTION_TIMEOUT_SECONDS=180` fits comfortably inside Vercel Hobby's **`300s`** hard ceiling.
   - `DB_USE_NULL_POOL=true` + Neon `-pooler` (`statement_cache_size=0`) prevents exhausted Neon connection slots and closed-event-loop pool errors across frozen Fluid instances.
   - OpenAPI docs disabled cleanly in non-dev environments if desired (`environment=production` disables `/docs`, `/redoc`, `/openapi.json`), strict HTTPS CORS set to `["https://cloudpulse-staging.vercel.app"]`, `TRUSTED_PROXY_HOPS=1`.
4. **Vercel Queues Subscriber (`app.worker.vercel_subscriber`):**
   - `[[tool.vercel.subscribers]]` registers `handle_vercel_billing_import` (`topic="billing-imports"`, `max_attempts=3`, `retry_after=30`).
   - Preserves PostgreSQL `BillingImportJob` outbox (`status="queued"` committed BEFORE publish), SHA-256 file duplicate detection (`duplicate_skipped`), open-month atomic replacement, audit logging, and `RetryAfter` exponential backoff (`min(300, 30 * delivery_count)`).
   - **Important:** Local Docker Compose retains `JOB_RUNNER_MODE=arq` + `MINIO` (`s3`) + `postgres:16` + `redis:7` unchanged.

---

## 9. Security & Testing Strategy (Local Pre-Deploy + Staging Post-Deploy Gates)

All existing `56` backend tests + `4` Playwright E2E tests stay intact. Expand automated test coverage alongside Code Changes #1–#5 to verify:
- **Authentication, RBAC & CSRF:** Registration, login, Argon2id, refresh rotation & reuse detection, logout `JTI` revocation, missing/invalid CSRF rejection on `/api/bff/*`, role checks (`owner`/`admin`/`analyst`/`viewer`).
- **RLS & Tenant Isolation:** Cross-tenant `X-Organization-Id` `403`, cross-tenant storage/Parquet URI rejection, shared PgBouncer connection transaction reset (`0` leaked rows), non-privileged `cloudpulse_app` role check (`rolbypassrls = f`).
- **Queue Retries & Duplicates:** Valid/tampered dispatch payloads, `DuplicateIdempotencyKeyError` handling, `RetryAfter` on transient errors, terminal failure stop at `max_attempts=3`, duplicate file SHA-256 skip (`0` double-counted rows), stale-job reconciliation endpoint security (`401`/`403` without `INTERNAL_CRON_SECRET`).
- **Storage & Upload Bounds:** Client-token authorization scoping (`@vercel/blob/client` only allows caller's `orgs/{org_id}/staging/{upload_id}/...` & `MAX_UPLOAD_BYTES`), magic-byte/zip-bomb/CSV-injection rejection, private Blob refusal of unauthenticated access.
- **Provider Outage & Limits:** Upstash quota exceeded (`ERR max requests limit exceeded`) -> fail-closed `503 AUTH_REVOCATION_UNAVAILABLE` (including demo sessions!), Neon cold-start / transient disconnect retry, rate-limiter degradation, `ingestion_timeout_seconds` timeout handling, simulated Vercel `503 DEPLOYMENT_PAUSED` handling in BFF.

---

## 10. Step-by-Step Live Execution Roadmap *(Gated on Explicit Authorization)*

1. **Approve & Implement Required Code Changes (#1–#5):** Browser Vercel Blob client-token upload route, `backend/vercel.json`, Redis `scan_iter` + loop-safe client, stale-job reconciliation endpoint, and automated tests; re-run full `./scripts/verify_stack.sh` and Playwright locally.
2. **Verify Vercel Hobby Large Functions Beta Gate Early (Dry-Run Deploy of `backend/`):** Before migrating databases/storage, test deploying the separate Vercel Hobby backend project with `ENVIRONMENT=staging` placeholders to empirically confirm **Vercel Hobby accepts the `825.28 MiB` Python bundle under Large Functions (`5 GB` Beta)** without requiring a Pro team setting! *(If Vercel blocks Large Functions on Hobby, STOP immediately and fall back to Google Cloud Run per `DEPLOYMENT_ARCHITECTURE_AND_READINESS.md`.)*
3. **Provision Persistent Free Services (Zero Card):** Create **Neon Free** project + database, **Upstash Free** Redis (`rediss://`, `noeviction`), and **Private Vercel Blob** store. Keep all existing Railway services intact.
4. **Run Neon Bootstrap & Alembic Migrations:** `bootstrap_roles.py --phase pre` -> `alembic upgrade head` -> `bootstrap_roles.py --phase post` -> data export/reconcile (if migrating existing records) + verify `FORCE RLS` (`19` tables) and `cloudpulse_app` (`rolbypassrls=f`).
5. **Configure Platform Secrets:** Set all `.env.production.example` secrets in Vercel Backend Project Env Vars (`ENVIRONMENT=production` or `staging`, `ENABLE_PUBLIC_DEMO=false`, `JOB_RUNNER_MODE=vercel_queue`, `STORAGE_BACKEND=vercel_blob`, `DB_USE_NULL_POOL=true`, Upstash `rediss://`, Neon `-pooler`), and update `BACKEND_INTERNAL_URL` in Frontend Project.
6. **Execute Full Live Staging Verification Suite:** `/ready` (`200`), Postgres RLS check, Upstash TLS logout revocation replay (`401`), Private Blob non-public read rejection, `@vercel/blob/client` upload -> Vercel Queue push processing -> Parquet DuckDB summary, duplicate re-upload parity, cross-tenant `403`, and backup/restore drill (`SOURCE_DATABASE_URL`).
7. **Cutover & Demo Enablement:** Once all gates pass, seed demo workspaces (`python -m app.modules.demo.seeder`), enable `ENABLE_PUBLIC_DEMO=true`, verify read-only demo & stateless What-If simulation cleanly, and monitor quotas.

---

## 11. Free-Tier Quota Monitoring & Financial Risk Assessment

| Provider | Hard Free Allowance | Expected Demo Usage (100 Sessions + 30 Uploads/mo) | Exceeded Behavior | Financial Risk |
| :--- | :--- | :--- | :--- | :--- |
| **Vercel Hobby** | `4` Active CPU-hrs, `360` GB-hrs, `1M` reqs, `1M` Queue ops, `100 GB` transfer | `~0.4–0.8` CPU-hrs (`10–20%`), `< 20k` reqs, `< 500` Queue ops | **Hard Pause (`503 DEPLOYMENT_PAUSED`)** | **`₹0.00`** (no card attached; rolling 30d pause) |
| **Neon Free** | `1 GB` storage, `100` CU-hrs/mo, `5 GB` egress | `~25–80 MB` storage, `~3–10` CU-hrs/mo | **Auto-suspends compute until cycle reset** | **`₹0.00`** (no card) |
| **Upstash Free** | `500,000` cmds/mo, `250 MB`, `10 GB` transfer | `~3,000–10,000` cmds/mo (`< 2%`) | **Rejects with `ERR max requests limit exceeded`** (`503` fail-closed auth) | **`₹0.00`** (no card) |
| **Vercel Blob Hobby** | `1 GB` storage, `10 GB` transfer, `10k` Simple / `2k` Adv ops | `~50 MB` storage, `~150` Adv ops (`< 8%`) | **Blocks Blob API requests until 30d reset** | **`₹0.00`** (no card) |

- **Primary Operational Risks:** (1) `4 CPU-hr/mo` Hobby limit can be tripped quickly by abusive traffic or repeated large forecasting runs (`ENABLE_PUBLIC_DEMO` + strict IP rate limits help mitigate); (2) Neon `5m` scale-to-zero adds `~0.5–1s` wake latency on idle first requests; (3) Vercel Blob `2,000` Advanced ops cap limits bulk automated E2E loops against live staging.

---

## 12. Rollback Strategy

- **Frontend / Backend Rollback:** Promote previous Vercel deployment instantaneously from Vercel Deployments (`< 10s`); toggle `ENABLE_PUBLIC_DEMO=false` immediately if demo abuse occurs.
- **Database & Storage Fallback:** Existing Railway Postgres and S3 bucket remain untouched and unmodified during migration; restoring `DATABASE_URL` / `S3_*` env vars (if pointing to non-expired container host) or restoring Neon pre-cutover branch snapshot reverts state without data loss.

---

## 13. Final Readiness Checklist & Verified Blockers

| Check | Status Today |
| :--- | :--- |
| Fail-closed Redis JWT revocation & sanitized error classification | **Implemented & verified locally** (`test_auth_redis_resilience.py`) |
| Dual dispatcher (`JOB_RUNNER_MODE=arq\|vercel_queue`) & subscriber | **Implemented & tested locally (mocked queue HTTP)** (`test_queue_dispatch.py`) |
| Neon `-pooler` `asyncpg` normalization & `FORCE RLS` isolation | **Implemented & verified locally (Postgres 16)** (`test_persistent_staging.py`) |
| Private `VercelBlobStorageBackend` server streaming & DuckDB support | **Implemented & tested locally (mocked SDK)** (`test_persistent_staging.py`) |
| Browser uploads directly to Private Vercel Blob (`@vercel/blob/client` / proxy) | **BLOCKER — Not implemented yet** (`presign` returns `501`) |
| Vercel Hobby Large Functions (`5 GB` Beta) empirical build acceptance | **BLOCKER — Unverified on live Vercel Hobby account** (`825.28 MiB > 500 MB GA`) |
| Replace `redis.keys()` + per-loop async Redis safety + stale-job reconciler | **Required code changes remaining before live cutover** |
| External Neon DB, Upstash TLS, Vercel Queues, & Vercel Blob live tests | **Not tested (external provisioning/deploys prohibited in this phase)** |

> **Honest Verdict:** CLOUDPULSE is **NOT deployment-ready for live Vercel Hobby cutover yet** until (1) the missing browser upload flow (`@vercel/blob/client` BFF route or `<= 4.5 MB` proxy), `backend/vercel.json`, `scan_iter`/loop-safe Redis hardening, and stale-job reconciler are implemented, and (2) an authorized dry-run deploy confirms Vercel Hobby accepts the `825.28 MiB` Python bundle under Large Functions Beta without requiring a Pro plan upgrade.
