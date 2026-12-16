# CLOUDPULSE — Vercel Hobby Feasibility Audit (Strict ₹0 Policy)

**Date:** 2026-12-15 (Refreshed against Priorities 1–4 repository state)  
**Scope:** Feasibility audit ONLY (zero code or infrastructure modifications during this audit).  
**Financial Constraint:** Absolute **₹0.00 / $0.00** spending, zero payment card overage risk, zero commercial upgrade required for staging/recruiter-demo validation.

---

## Final Verdict

**`FEASIBLE WITH FUNCTIONAL COMPROMISES`**

Deploying CLOUDPULSE's backend on **Vercel Hobby (`$0/mo`, no credit card, hard-capped)** paired with **Upstash Redis Free (`rediss://`, `$0/mo`, no credit card)** is **financially safe at ₹0.00** and accommodates CLOUDPULSE's current **`825.28 MiB`** (`77` packages = `824.64 MiB` + `0.64 MiB` `app/` source) Python dependency footprint inside a **`2 GB RAM / 1 vCPU`** runtime (`300s` Fluid Compute timeout) **only if** four concrete functional and licensing compromises are explicitly accepted:
1. **Serverless Queue Adapter & Upload Constraint:** Persistent `arq` polling cannot run on Vercel; `JOB_RUNNER_MODE=vercel_queue` (`vercel-queue==0.11.4` Public Beta) has been implemented alongside `arq`. Additionally, if migrating object storage off Railway's expiring S3 bucket onto **Private Vercel Blob (`vercel-blob==0.6.4`)**, Python SDK presigned browser uploads are unsupported (`HTTP 501 PRESIGNED_URL_UNSUPPORTED` until a `@vercel/blob/client` Next.js BFF token route or `<= 4.5 MB` upload proxy is added).
2. **Beta & Rolling Hard-Cap Exposure:** Exceeds Vercel's **`500 MB`** standard Python bundle cap by **`~325 MiB`**, forcing reliance on **Large Functions (`5 GB` Public Beta via Fluid Compute)**, plus accepting **`4` Active CPU-hours / rolling 30 days** hard-pause risk (`503 DEPLOYMENT_PAUSED`).
3. **Strictly Non-Commercial Hobby Terms:** Valid ONLY for a personal portfolio / recruiter demonstration and non-commercial staging evaluation — **prohibited** for commercial multi-tenant SaaS operations.
4. **Railway Trial Expiry Mitigation:** Existing Railway `Postgres` and `cloudpulse-billing-staging` S3 Bucket live on an **expiring 30-day Trial (`2` projects / `5` services across the workspace; `95.8%` through billing period)** that violates Railway's permanent Free Plan cap (`1` project / `3` services) and **will suspend after trial expiry** unless migrated to permanently free, cardless equivalents (**Neon Postgres Free** + **Vercel Blob Hobby**).

---

## Check 1: Python Bundle Limit & Large Functions (5 GB Beta) on Hobby

Verified against Vercel Functions documentation and installed `vercel-functions` specification:
- **Standard Uncompressed Limit:** `250 MB` general runtimes; **`500 MB` for Python 3.12+**.
- **Large Functions (Public Beta):** Raises the uncompressed bundle limit to **`5 GB`** on **Fluid Compute** (active by default on new eligible projects or opted in via `VERCEL_SUPPORT_LARGE_FUNCTIONS=1`; incompatible only with Secure Compute / Static IPs).
- **Hobby Plan Eligibility & Caveat:** Official `Plan Limits at a Glance` lists **`500 MB` Python, `5 GB` with Large Functions beta** across **Hobby, Pro, and Enterprise**. Alternative container execution via **`Dockerfile.vercel`** (Beta) uses Vercel Container Registry (`15 GB` max image, `10` repos / `50` images on Hobby).
- **Audit Risk Note:** Because `Large Functions` and `Dockerfile.vercel` are **Public Beta**, an empirical test deployment on Hobby (`rootDirectory: "backend"`) is required when approved to confirm the exact build pipeline accepts `~857 MiB` uncompressed without hitting undocumented Hobby upload/build-time timeouts.

---

## Check 2: Measured CLOUDPULSE Production Dependency Bundle vs Limits

Executed exact transitive dependency traversal across the current `cloudpulse-backend` container (`importlib.metadata` BFS over `[project.dependencies]` in `pyproject.toml`, excluding `[dev]` extras `pytest`, `ruff`, `bandit`, `mypy`, `pip-audit`, `httpx`, `types-redis`):

- **Production Packages Count:** **`77`** packages (including `vercel-queue==0.11.4` and `vercel-blob==0.6.4`)
- **Measured Production Dependencies (Uncompressed):** **`824.64 MiB`** (`~864.7 MB`)
- **Application Source (`/app/app`, excluding `__pycache__`):** **`0.64 MiB`** (`~0.67 MB`)
- **Total Runtime Backend Footprint:** **`825.28 MiB`** (`~865.4 MB` / `0.81 GiB`)

| Top Production Packages (`site-packages`) | Uncompressed Size (`MiB`) |
| :--- | ---: |
| `polars-runtime-32` | `163.89` |
| `scipy` | `141.67` |
| `pyarrow` | `137.25` |
| `pandas` | `69.16` |
| `numpy` | `60.40` |
| `statsmodels` (`statsforecast` dependency) | `58.25` |
| `duckdb` | `53.11` |
| `botocore` | `22.76` |
| `sqlalchemy` | `22.46` |
| `cryptography` | `14.32` |
| `asyncpg` | `14.08` |
| `polars` | `8.43` |
| `pydantic-core` | `4.86` |
| `narwhals` | `4.68` |
| **Other `63` packages** | **`49.32`** |

**Result:**
- Standard `500 MB` Python Limit: **FAILS** (`825.28 MiB` / `~865 MB` exceeds `500 MB` by **`~365 MB`**; even stripping everything except `polars`+`pyarrow`+`scipy`+`duckdb` alone = `496 MiB`).
- `5 GB` Large Functions Beta (Fluid Compute) / `Dockerfile.vercel`: **FITS (`825.28 MiB` = `16.1%` of `5 GB`)** (still subject to empirical Vercel build validation on an authorized deploy).

---

## Check 3: Vercel Hobby Non-Commercial Policy vs CLOUDPULSE Use Case

- **Official Policy:** Vercel's Hobby plan is strictly limited to **personal, non-commercial use** (personal projects, learning, evaluation, and non-commercial portfolios). Revenue-generating products, commercial client deployments, or commercial SaaS offerings require Vercel Pro (`$20/seat/mo`).
- **Verdict by Phase:**
  - **Portfolio / Student Recruiter Demonstration & Staging Validation (synthetic demo data, zero commercial billing, zero external customer production accounts):** **Compliant** with Hobby terms.
  - **Public Multi-Tenant Commercial Launch (Phase 10+ production SaaS serving real companies):** **NOT compliant** with Vercel Hobby; commercial launch requires upgrading to a paid tier or paid backend infrastructure.

---

## Check 4: Verified Vercel Hobby Fluid Compute Quotas

| Resource / Parameter | Verified Vercel Hobby Limit | Compatibility with CLOUDPULSE |
| :--- | :--- | :--- |
| **Memory & vCPU** | Fixed **`2 GB` RAM / `1 vCPU`** (Standard tier, non-configurable on Hobby) | **Fits** (`uvicorn` `408.6 MiB` `VmRSS` + Polars/DuckDB/AutoETS `288.4 MiB` peak comfortably inside `2,048 MiB`) |
| **Execution Duration** | **`300 seconds`** default & maximum (cannot raise to `800s`/`1800s`) | **Fits** (`ingestion_timeout_seconds = 180`; PVM/forecasting APIs take `< 2s`) |
| **Active CPU** | **`4 hours / month`** (`14,400` CPU-seconds; timer pauses on network/DB/S3 I/O waits) | **Fits light recruiter demo** (`~100` sessions + `50` uploads ≈ `1,500–2,500` CPU-sec = `10–17%`); **risk of rolling pause on heavy load testing** |
| **Provisioned Memory** | **`360 GB-hours / month`** (`180` instance wall-clock hours at `2 GB`) | **Fits light recruiter demo** |
| **Function Invocations** | **`1,000,000 / month`** | **Fits** |
| **Request / Response Body** | **`4.5 MB`** cap (`413 FUNCTION_PAYLOAD_TOO_LARGE` unless streamed) | **Fits** (`max_api_json_body_bytes = 2 MiB`; file uploads go direct browser → S3 presigned URL; CSV export requires `StreamingResponse`) |
| **Fast Data Transfer** | **`100 GB / month`** | **Fits** |
| **Overage Behavior** | **Hard pause (`503 DEPLOYMENT_PAUSED`) across rolling 30-day window** | **₹0.00 guaranteed** — never auto-charges; downside is no auto-resume until rolling window frees up |

---

## Check 5: Vercel Queues on Hobby (Availability, Quotas & Restrictions)

- **Availability on Hobby:** **Yes (`Public Beta`)** — supported in Python (`vercel-queue` SDK) alongside FastAPI.
- **Verified Hobby Quota:** **`1,000,000` Queue API operations / month** at `$0` (`send`, `receive`, `delete`, visibility changes, push notifications; `4 KiB` chunk accounting; max `100 MB` payload; `60s`–`7 day` TTL, `24h` default).
- **Restrictions:**
  - **Public Beta status** (subject to breaking SDK/platform changes).
  - Consumer invocations draw from the same **`4 CPU-hour / mo`** Hobby Active CPU pool and **`300s`** maxDuration cap.
  - **At-least-once delivery** requires idempotent handlers (already satisfied by CLOUDPULSE's `BillingImportJob` + SHA-256/`idempotency_hash` deduplication).
  - Requires keeping the existing Vercel frontend project (`cloudpulse-staging`) untouched by hosting backend + queue consumer inside a **separate Hobby backend project** (`rootDirectory: "backend"`).

---

## Check 6: Upstash Redis Free Limits & Post-500K Failure Behavior

- **Hard Limits:** `$0/mo`, **no credit card**, **`500,000` commands / month**, **`250 MB` storage**, **`10 GB / mo` bandwidth**, **`10,000` cmd/s**, native **`rediss://` TLS**.
- **Exact Behavior Above 500,000 Commands:**
  - Upstash **does not charge you** and **does not delete your data**.
  - **Every subsequent Redis command fails immediately with:** `ERR max requests limit exceeded` until the monthly reset.
- **Exact Impact Verified in CLOUDPULSE Source Code (REMEDIATED):**
  - `enforce_rate_limit` ([core/rate_limit.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/rate_limit.py)) preserves its fail-open policy on Redis outages and now logs sanitized `reason=classify_redis_error(exc)` + `error_type` rather than raw `str(exc)`.
  - **PRIORITY 1 REMEDIATION APPLIED:** `get_authenticated_principal` ([dependencies/auth.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/dependencies/auth.py)) and `logout` ([auth/service.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/auth/service.py)) now handle `RedisError` (connection errors, timeouts, and Upstash `ERR max requests limit exceeded`) **strictly fail-closed** with **`HTTP 503` (`AUTH_REVOCATION_UNAVAILABLE`)** via `ServiceUnavailableError` ([core/exceptions.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/exceptions.py)), never authorizing an unverifiable token, preserving `401` distinction for missing/invalid/expired/revoked tokens, committing PostgreSQL refresh-token revocation during `logout` outages, and logging zero tokens or Redis credentials (`test_auth_redis_resilience.py`).

---

## Check 7: Safe Alternative to Continuous ARQ Polling (Durability, Retries & Idempotency)

Replace continuous `0.5s` `arq` polling (`5.18M` Redis cmds/mo) with **Outbox + Vercel Queues Push Dispatch**:

1. **Durable Database Intent (Unchanged):** `/api/v1/ingestion/complete` commits `BillingImportJob(status="queued")` inside PostgreSQL (`cloudpulse_app` under `SET LOCAL` RLS) *before* dispatching.
2. **Idempotent Enqueue:** Publish `{ organization_id, job_id, storage_key, filename, provider_hint, user_id }` via `vercel-queue` with `idempotency_key=f"import-{job.id}"` (24h dedupe).
3. **Bounded `300s` Consumer (`api/queues/billing_import`):**
   - Executes existing `run_ingestion_job(...)` using `worker_db_session()`.
   - `UploadValidationError` -> marks `BillingImportJob(status="failed")` and **acknowledges** message cleanly (zero wasted retries).
   - Transient S3/Postgres exception -> throws to trigger **`vercel-queue` exponential backoff retry** up to `maxDeliveries = 3` (poison message marked `failed` after attempt 3).
   - **Row-Level Safety:** Existing file SHA-256 fingerprint, per-row `idempotency_hash`, and open-month atomic snapshot replacement prevent duplicate financial rows across at-least-once redeliveries.
4. **Orphan Recovery:** Hobby Vercel Cron is limited to `1x/day` (`2` crons max). Use `1` daily Hobby Cron (or a `$0`-spend-capped GitHub Actions workflow) hitting a secret-protected internal reconcile endpoint to re-queue any `queued` / stale `processing` Postgres jobs older than `10 min`.
5. **Local Docker Preservation:** Keep `WorkerSettings` (`arq`) gated behind `JOB_RUNNER_MODE=arq` (default locally) vs `JOB_RUNNER_MODE=vercel_queue` (serverless mode).

---

## Checks 8 & 9: Railway PostgreSQL & S3 Trial Expiration Reality

Verified directly from `get-bill` and `docs.railway.com`:
- **Current Railway Status:** Workspace `J.Hemanth's Projects` (`e7bb04f8-9d95-4354-acea-0fbc97cf3fe5`) is on Railway's **30-day Trial** (`billing period 2026-12-08 → 2026-12-15`, **`95.8%` elapsed**; `$0.31` usage covered by `$5.00` credits, no paid plan).
- **What Happens When Trial Ends (Official Railway Docs):**
  - *"After 30 days pass or the $5 is spent, the trial ends and your services stop."*
  - *"When the trial ends, bucket access is suspended and files become unavailable."*
  - Post-trial **Free Plan** strictly permits **`1` project with up to `3` services (`0.5 GB` DB volume, `0.5 GB` RAM, `1` `10 GB` bucket, idle sleep)**.
- **Direct Implication for CLOUDPULSE:** Because `virtuous-adaptation` already occupies Project #1 (`3` services), **`cloudpulse-staging` (`Postgres`, `Redis`, `cloudpulse-billing-staging` Bucket in Project #2) CANNOT remain available indefinitely on Railway Free Plan once the 30-day Trial expires.**
- **Zero-Cost Permanent Fallback Path (No Credit Card, Hard-Capped):**
  - **PostgreSQL:** Migrate staging schema (`alembic upgrade head` + `bootstrap_roles.py`) to **Neon Postgres Free** (`$0/mo`, **no credit card**, `1 GB` storage, `100 CU-hours/mo`, `5 GB` egress, TLS `ssl=require`, suspends compute at cap and never auto-bills). Note: verify `FORCE ROW LEVEL SECURITY` + custom role `cloudpulse_app` creation cleanly on Neon Postgres!
  - **Object Storage:** Migrate `StorageBackend` presign/object storage to **Vercel Blob Hobby** (hard-capped `$0/mo`, no card, never auto-charges) **or** accept Railway S3 only if `virtuous-adaptation` + Railway Free Plan slot constraints are consolidated into 1 project (which violates leaving `virtuous-adaptation` untouched!).

---

## Check 10: Can Deployment Succeed Without Moving to a Paid Plan or Activating Billing?

**Yes — strictly for a non-commercial staging & portfolio recruiter demo**, **zero payment cards and zero paid subscriptions are required** across the entire stack (`Vercel Hobby Frontend` + `Vercel Hobby Backend/Queues` + `Upstash Redis Free` + `Neon Postgres Free` + `Vercel Blob Hobby`, using Railway staging DB/S3 temporarily only until the 30-day Railway Trial ends).

- **Honest Trade-Off Summary**
- **Financial Risk:** **`₹0.00 / $0.00` guaranteed** (no cards attached, hard pause/rejection on caps).
- **Compromises Accepted:** ~50 LOC `vercel-queue` adapter + `Vercel Blob` adapter (when Railway Trial ends), reliance on Vercel Public Beta (`Large Functions` + `vercel-queue`), cold-start pauses if `4 CPU-hr/mo` Hobby ceiling is hit, and **strictly non-commercial usage**.
- **Production SaaS Reality:** Launching CLOUDPULSE commercially to paying multi-cloud organizations still requires paid infrastructure (e.g., Railway Hobby/Pro or Cloud Run/managed Postgres) and cannot legally or reliably run on Vercel Hobby.

---

## Post-Audit Remediation Design (Priorities 2–4)

### Priority 2: Verified Vercel Queues Python Adapter (`JOB_RUNNER_MODE`) — **IMPLEMENTED LOCALLY (CLOUD DEPLOY PENDING)**
- **Official Python SDK Installed & Verified:** `vercel-queue==0.11.4` (`Python 3.12`) installed in backend/worker images alongside `pyproject.toml` `[tool.vercel]` + `[[tool.vercel.subscribers]]` configuration (`app.worker.vercel_subscriber`).
- **Zero Business-Logic Duplication:** Implemented shared [`BillingImportDispatchPayload`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/queue_contract.py) validation and `execute_billing_import_job(...)`, provider-selected [`IngestionDispatcher`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/dispatcher.py) (`JOB_RUNNER_MODE=arq` default vs `JOB_RUNNER_MODE=vercel_queue`), and [`handle_vercel_billing_import`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/worker/vercel_subscriber.py) with `RetryAfter`, `DuplicateIdempotencyKeyError` idempotency, cross-tenant RLS/prefix guards, and full ARQ preservation.
- **Documentation & Verification Boundary:** See [QUEUE_DISPATCH_ARCHITECTURE.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/QUEUE_DISPATCH_ARCHITECTURE.md). All local unit/integration tests pass with mocked Vercel Queue network sends (`test_queue_dispatch.py`) and real ARQ worker tests (`test_ingestion_pipeline_e2e.py`, `test_health.py`); live Vercel cloud deployment/delivery remains **unverified** until an authorized deployment is executed.

### Priority 3: Persistent Free-Staging Stack Compatibility (Neon + Vercel Blob + Upstash) — **IMPLEMENTED LOCALLY (CLOUD PROVISIONING PENDING)**
- **Neon PostgreSQL Free (`1 GB`, `100 CU-hrs/mo`, 5-min scale-to-zero, no card, suspends on limit):** Compatible with CLOUDPULSE without SQLite substitutes. [database.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/database.py), [alembic/env.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/alembic/env.py), and [bootstrap_roles.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/bootstrap_roles.py) normalize Neon query flags (`sslmode`, `channel_binding`) for `asyncpg`, automatically set `statement_cache_size=0` on `-pooler` PgBouncer hosts, support `DB_USE_NULL_POOL=true`, enforce direct non-pooled `MIGRATION_DATABASE_URL`, and preserve `SET LOCAL` RLS (`cloudpulse_app` `NOBYPASSRLS` + `FORCE ROW LEVEL SECURITY`). [backup_and_restore.sh](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/scripts/backup_and_restore.sh) rejects `-pooler` URLs cleanly.
- **Vercel Blob (`vercel-blob==0.6.4` inside `StorageBackend`):** Implemented [`VercelBlobStorageBackend`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/storage.py) (`STORAGE_BACKEND=vercel_blob`, strictly enforcing `access="private"`, streaming uploads/downloads, bounded retries, key validation, and DuckDB `vercel-blob://` support in [duckdb_service.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/analytics/duckdb_service.py)). **Verified SDK limitation:** `vercel-blob==0.6.4` does NOT provide presigned PUT/GET URL generation or `generateClientTokenFromReadWriteToken`; `generate_presigned_*` safely raises `StorageOperationNotSupportedError` (`HTTP 501 PRESIGNED_URL_UNSUPPORTED` on `/uploads/presign`) rather than leaking `BLOB_READ_WRITE_TOKEN` or using `access="public"`. Direct browser uploads onto private Vercel Blob require a future JS `@vercel/blob/client` BFF token route or a `<= 4.5 MB` backend proxy upload route. See [PERSISTENT_STAGING_ARCHITECTURE.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/PERSISTENT_STAGING_ARCHITECTURE.md).

### Priority 4: Three-Environment Deployment Topology Separation
| Tier | Compute & Queue | Database, Cache & Object Storage | Purpose & Demo Gate |
| :--- | :--- | :--- | :--- |
| **A. Local Dev** | Docker Compose (`backend` FastAPI + `worker` ARQ + `frontend`) | Local `postgres:16` + `redis:7` + `minio` | Full-fidelity development & regression testing (`ENABLE_PUBLIC_DEMO=true` locally) |
| **B. Non-Commercial Portfolio Staging** | Vercel Hobby Frontend (`cloudpulse-staging.vercel.app`) + separate Vercel Hobby Backend (`Large Functions 5 GB` + `vercel-queue`, `maxDuration=300s`, `2 GB` RAM) | Railway staging DB/S3 during trial → **Neon Postgres Free** + **Vercel Blob Hobby** + **Upstash Redis Free (`rediss://`)** | Zero-card portfolio/recruiter evaluation (`ENABLE_PUBLIC_DEMO=false` until backend security + live E2E pass) |
| **C. Commercial Production** | Paid container PaaS / cloud containers (`>= 2 GB` RAM, dedicated API + ARQ workers, multi-replica) | Dedicated managed PostgreSQL 16+ + TLS Redis + S3/R2 storage with automated PITR backups | Commercial multi-tenant SaaS workloads without Hobby non-commercial or `4 CPU-hr` limits |
