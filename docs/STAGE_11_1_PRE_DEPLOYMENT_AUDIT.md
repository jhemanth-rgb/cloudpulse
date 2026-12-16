# CLOUDPULSE — Stage 11.1 Pre-Deployment Security and Compatibility Audit

**Date:** December 15, 2026  
**Audited Branch:** `stage-11-serverless-compat` (branched cleanly from `main` @ `2b5e5c7`)  
**Audit Scope:** Full code, configuration, security, migration, queue, storage, Redis, ARQ, and official Vercel provider-compatibility review prior to any cloud deployment or data migration.  
**Actions Restricted / Not Taken:** Zero cloud deployments, zero account/billing edits, zero external migrations, zero Railway modifications, and zero Git commits/pushes were performed.

---

## Executive Verdict

# **BLOCKED — FIXES REQUIRED**

While the Stage 11 security foundations (PostgreSQL `FORCE ROW LEVEL SECURITY`, fail-closed Redis revocation checks, CSRF/Origin BFF checks, Private Vercel Blob single-pathname tokens, and ARQ local preservation) pass all **59** backend tests, **5** Playwright E2E tests, static analyzers, and secret scans locally, **controlled provider validation is currently BLOCKED** by two verified code/configuration defects plus one external Hobby platform gate:

1. **BLOCKING CODE DEFECT — Vercel Cron HTTP Method & Secret Env Var Mismatch (`405` / `503` in Production):**  
   [`backend/vercel.json`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/vercel.json) configures a daily Cron hitting `/api/v1/internal/ingestion/reconcile-stale`. Official Vercel Cron documentation confirms that Vercel Cron Jobs **always send HTTP `GET` requests** and authenticate using **`Authorization: Bearer <CRON_SECRET>`** populated from **`CRON_SECRET`**. However, [`backend/app/modules/ingestion/router.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/router.py#L102-L123) registers **only `@internal_router.post("/reconcile-stale")`** and reads **`INTERNAL_CRON_SECRET`** ([`config.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/config.py#L105)). Live Vercel Cron invocations would fail with **`405 Method Not Allowed`** (and **`503 INTERNAL_CRON_UNCONFIGURED`** unless `INTERNAL_CRON_SECRET` is manually duplicated alongside `CRON_SECRET`).
2. **BLOCKING RELIABILITY DEFECT — Unwired `blob_timeout_seconds` in `VercelBlobStorageBackend`:**  
   [`config.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/config.py#L87) and [`storage.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/storage.py#L327) store `self._timeout_seconds = settings.blob_timeout_seconds` (`30.0`s default), **but never pass timeout parameters to `blob_sync` (`head_blob`, `stream_blob`, `put_blob`, `copy_blob`, `delete_blob`) in [`storage.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/storage.py#L395-L464)**. Stalled Vercel Blob requests therefore ignore CLOUDPULSE's configured storage timeout.
3. **UNRESOLVED PLATFORM GATE — `825.29 MiB` Runtime Bundle vs `500 MB` Standard Python Cap on Hobby:**  
   The deployable runtime bundle measures **`825.29 MiB`** (~`865.4 MB`), exceeding Vercel's GA **`500 MB`** Python cap by ~`365 MB`. While official Vercel documentation states Large Functions Beta (`up to 5 GB` via `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` on Fluid Compute) is available to eligible Hobby/Pro/Enterprise projects, Hobby acceptance cannot be confirmed locally without an authorized test build after fixing Defects #1 and #2.

---

## 1. Stage 11 Code & Architecture Review (Tasks 1 & 11)

| Component | Audit Result | Verified Evidence / Notes |
|---|---|---|
| FastAPI + Next.js BFF boundaries | **PASS** | HttpOnly/SameSite cookies, CSRF + Origin checks, and JWT + `X-Organization-Id` validation remain intact across [`bff-auth.ts`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/src/lib/bff-auth.ts) and [`[...path]/route.ts`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/src/app/api/bff/%5B...path%5D/route.ts#L16-L38). `/api/v1/internal/*` is excluded from `ALLOWED_PATH_RE`. |
| Cron endpoint method & secret binding | **FAIL (Blocking)** | [`router.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/router.py#L102-L123) only exposes `POST` (Vercel Cron sends `GET`) and validates `INTERNAL_CRON_SECRET` instead of `CRON_SECRET`. Note also Vercel Crons run **only on Production** deployments, not Preview deployments. |
| Vercel Blob storage timeouts & env pinning | **FAIL (Blocking)** | `self._timeout_seconds` ([`storage.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/storage.py#L327)) is unused across all `blob_sync` operations ([`L395-L464`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/storage.py#L395-L464)). Additionally, [`storage.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/storage.py#L331-L334) mutates `os.environ` only when `BLOB_READ_WRITE_TOKEN` is absent, which would ignore updated credentials if warm container reuse swapped tokens via `Settings`. |
| Unnecessary refactoring / regressions | **PASS** | `git diff` confirms minimal surgical changes isolated to serverless compatibility without touching core analytics math, forecasting engines, optimizer logic, or auth middleware. |

---

## 2. Vercel Entrypoints, Function Configuration & Hobby Eligibility (Tasks 2 & 3)

### Entrypoints & Configuration
- [`backend/pyproject.toml`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/pyproject.toml#L35-L40) configures:
  - `[tool.vercel]` `entrypoint = "app.main:app"`
  - `[[tool.vercel.subscribers]]` `entrypoint = "app.worker.vercel_subscriber"`
- [`backend/vercel.json`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/vercel.json) defines `maxDuration: 300` and `excludeFiles: "tests/**"` for both `app/main.py` and `app/worker/vercel_subscriber.py`, plus `"crons": [{"path": "/api/v1/internal/ingestion/reconcile-stale", "schedule": "0 2 * * *"}]`.
- [`backend/.vercelignore`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/.vercelignore#L1-L11) strips `tests/`, caches, `.env*`, Dockerfiles, and markdown docs from uploads.
- **Configuration Observations:**
  - `maxDuration: 300` matches official Vercel **Hobby Fluid Compute** default & hard ceiling (**300 seconds**, cannot be raised on Hobby).
  - Official Vercel Python Queues docs configure subscribers via `[[tool.vercel.subscribers]]` in `pyproject.toml` and key FastAPI `maxDuration` in `vercel.json` to `app/main.py`. Whether `vercel.json`'s `"app/worker/vercel_subscriber.py"` `"excludeFiles"` entry overrides subscriber packaging cleanly is unverified without a live Vercel build.
  - Because `frontend/` and `backend/` are separate Vercel projects when deployed standalone, enabling Vercel Authentication / Deployment Protection on a Preview backend would block Next.js BFF calls unless `VERCEL_AUTOMATION_BYPASS_SECRET` (`x-vercel-protection-bypass`) forwarding is configured on the BFF client.

### Large Functions Beta & Hobby Restrictions
- **Measured Bundle Footprint** ([`STAGE_11_COMPLETION_REPORT.md`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/STAGE_11_COMPLETION_REPORT.md#L42-L45)): `77` runtime dependencies (`824.64 MiB`, including `polars`, `duckdb`, `pyarrow`, `pandas`, `statsforecast`, `numpy`, `scipy`) + `app/` source (`0.65 MiB`) = **`825.29 MiB`**.
- **Official Docs Check:** Standard Vercel Python uncompressed cap is **`500 MB`**. Vercel Large Functions Public Beta expands Fluid Compute Python bundles up to **`5 GB`** via `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` (incompatible with Secure Compute / Static IPs) and lists Hobby/Pro/Enterprise availability, while warning that system enrollment and beta eligibility must pass during build.
- **Plan Restriction:** Vercel Hobby strictly forbids commercial SaaS operation — controlled deployment is valid **only** for non-commercial portfolio/recruiter demonstration (`ENABLE_PUBLIC_DEMO=false` until all live checks pass).

---

## 3. Vercel Queues Adapter Audit (Task 4)

- **Dispatch & Idempotency:** [`ArqIngestionDispatcher`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/dispatcher.py) and `VercelQueueIngestionDispatcher` preserve `idempotency_key = f"billing-import:{payload.job_id}"`; `DuplicateIdempotencyKeyError` returns the job ID idempotently without duplicate queue execution.
- **Payload Validation & Tenant Boundary:** [`BillingImportDispatchPayload`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/queue_contract.py#L24-L52) enforces UUID types, strict filename/extension sanitization, and `staging_key` containment inside `orgs/{organization_id}/staging/` (rejecting `..` traversal). Invalid payloads delivered to [`handle_vercel_billing_import`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/worker/vercel_subscriber.py#L34-L45) are logged (`vercel_queue_invalid_payload_dropped`) and ACKed permanently rather than retried.
- **Retries, Timeouts & Database Idempotency:**
  - `ingestion_timeout_seconds = 180` ([`queue_contract.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/queue_contract.py#L69-L81)) finishes safely within Fluid Compute's `300`s ceiling.
  - Permanent validation errors (`UploadValidationError`) return early without triggering queue retries; transient execution errors raise `TransientIngestionExecutionError`, converting to `RetryAfter(delay=min(300, 30 * delivery_count), reason="transient_ingestion_error")` ([`vercel_subscriber.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/worker/vercel_subscriber.py#L60-L71)).
  - [`run_ingestion_job`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/pipeline.py#L90-L190) sets `SET LOCAL` tenant context, short-circuits on `completed` / `duplicate_skipped`, verifies SHA-256 content hashes, and restores `set_tenant_context` after each intermediate `commit()`.
- **Exhausted Retry Gap:** Once `delivery_count >= max_attempts` (`3`), `vercel_subscriber.py:71` re-raises; any job stranded in `queued`/`processing` depends on stale-job cron reconciliation — which is blocked until **Defect #1** is resolved.

---

## 4. Private Vercel Blob Client-Token Upload Audit (Task 5)

| Security Control | Implementation Verified | Verdict |
|---|---|---|
| Browser upload fallback | [`frontend/src/app/imports/page.tsx`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/src/app/imports/page.tsx#L123-L176) falls back to `POST /api/bff/v1/ingestion/blob-upload` + `@vercel/blob/client` (`access: "private"`) only on `501 PRESIGNED_URL_UNSUPPORTED`. | **PASS** |
| BFF authentication & CSRF | [`blob-upload/route.ts`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/src/app/api/bff/v1/ingestion/blob-upload/route.ts) validates CSRF double-submit + Origin/Referer via [`bff-auth.ts`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/src/lib/bff-auth.ts) and forwards JWT/org headers to FastAPI. | **PASS** |
| Authorization, RBAC & demo block | [`authorize_client_upload`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/router.py#L51-L59) enforces JWT auth, Redis fail-closed check, `uploads:create` RBAC, `20/hour` rate limit, demo session block, and file size/extension validation. | **PASS** |
| Scoped client token | Server mints a **5-minute**, **single-pathname** (`orgs/{org_id}/staging/{upload_id}/{safe_name}`), `addRandomSuffix: false`, size-capped client token from `BLOB_READ_WRITE_TOKEN` (`503 BLOB_STORAGE_UNCONFIGURED` if missing). `BLOB_READ_WRITE_TOKEN` never leaves server memory. | **PASS** |
| Completion prefix & size check | [`complete_upload`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/service.py#L180-L202) validates `storage_key.startswith(f"orgs/{tenant.organization_id}/staging/{payload.upload_id}/")` and deletes invalid/oversized blobs. | **PASS** |
| Backend Blob delivery & timeout | [`storage.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/storage.py#L389-L464) enforces `access="private"` (`501` on `generate_presigned_get_url` / `put_url`), but ignores `self._timeout_seconds`. | **PARTIAL (Defect #2)** |

---

## 5. Serverless Redis & Database / Migration Security Audit (Tasks 6, 7 & 8)

### Redis Serverless Lifecycle (`core/redis.py` & `pipeline.py`)
- [`core/redis.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/redis.py): Tracks async Redis clients per active event loop in a `WeakKeyDictionary` so fluid/serverless loop reuse never hits closed transports.
- [`config.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/config.py#L108-L113): `effective_redis_health_check_interval` defaults to `0` when `job_runner_mode == "vercel_queue"` (removing idle health `PING` traffic against Upstash's `500,000`/month Free cap) and `30` in `arq` mode.
- [`pipeline.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/pipeline.py#L472-L485): Replaced blocking `KEYS` with cursor-based `scan_iter(..., count=100)`.
- Priority 1 fail-closed revocation (`503 AUTH_REVOCATION_UNAVAILABLE`) remains strictly enforced (`test_auth_redis_resilience.py` PASSED).

### Stale-Job Reconciliation (`0008` Migration & Service Loop)
- [`20261215_0008_stage11_stale_job_reconcile_fn.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/alembic/versions/20261215_0008_stage11_stale_job_reconcile_fn.py): Defines `ingestion_list_stale_jobs(p_cutoff TIMESTAMPTZ)` with `SECURITY DEFINER SET search_path = public, pg_temp`, exposing only `(organization_id, id, status)` for stale `queued`/`processing` jobs, revoking `PUBLIC`, and granting `EXECUTE` only to `cloudpulse_app`.
- [`reconcile_stale_jobs`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/service.py#L150-L171): Explicitly invokes `set_tenant_context(session, org_id)` on every job iteration before updating status under `FORCE ROW LEVEL SECURITY` and writing `ingestion.reconciled_stale` audit events.

### Alembic Chain & Database Lifecycle
- Linear single-head Alembic history verified (`20261210_0001` -> `20261215_0008 (head)`).
- [`env.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/alembic/env.py#L27-L68) uses `MIGRATION_DATABASE_URL` + `NullPool` (and [`config.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/config.py#L162-L167) forbids `-pooler` hosts on `MIGRATION_DATABASE_URL` in staging/production).
- [`database.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/database.py#L24-L130) normalizes libpq `sslmode`/`channel_binding`, sets `statement_cache_size=0` for `-pooler` endpoints, supports `DB_USE_NULL_POOL=true`, and uses transaction-local `set_config('app.current_tenant_id', :org_id, true)` for every tenant query.

---

## 6. Mismatches Between Local Tests & Actual Provider Behavior (Task 9)

| Area | Local Test Setup | Live Managed Provider Behavior | Audit Impact |
|---|---|---|---|
| Vercel Cron `/reconcile-stale` | Directly tests FastAPI `POST` + `INTERNAL_CRON_SECRET` locally | Vercel Cron **always issues `GET`** with **`CRON_SECRET`** on **Production only** | **Blocking Defect #1 (`405` / `503`)**; Preview lacks automatic cron execution |
| Python bundle limit | Built locally inside Docker (`pip` without 500 MB upload guard) | Vercel GA Python limit is **`500 MB`**; CLOUDPULSE runtime is **`825.29 MiB`**, relying on **`VERCEL_SUPPORT_LARGE_FUNCTIONS=1`** beta | High build-gate uncertainty on Hobby |
| Vercel Queues | HTTP publish & `vercel_subscriber` invoked directly with mocked `vercel.queue` | Real push delivery, visibility lease extension, `RetryAfter`, and Hobby quotas | Unverified end-to-end delivery latency & Hobby quota burn |
| Private Vercel Blob | Mocked `vercel.blob.sync` + Playwright CSRF `Blob` API checks | Live Private Store CDN/edge streaming + direct multipart browser upload | Missing live smoke test; **Defect #2** (`blob_timeout_seconds` unwired) |
| Redis / Upstash | Local plaintext `redis:7-alpine` without quota caps | Upstash `rediss://` TLS, per-command network RTT, `500,000` cmd/mo hard throttle | Quota exhaustion triggers intentional `503` fail-closed auth |
| Postgres / Neon Free | Always-warm local PostgreSQL 16 | Neon Free suspends after 5m inactivity (cold wake RTT) + PgBouncer `-pooler` transaction pooling | Requires `DB_USE_NULL_POOL=true` + cold-start latency tolerance |

---

## 7. Local Verification Results & Staging Preservation (Tasks 10 & 12)

All verification commands below were executed cleanly during this Stage 11.1 audit on `stage-11-serverless-compat`:

- **`./scripts/verify_stack.sh`** (`exit 0`):
  - **Backend `pytest`:** **`59 passed in 14.21s`** (including `test_stage11_serverless_compat.py`, `test_queue_dispatch.py`, `test_persistent_staging.py`, `test_auth_redis_resilience.py`, `test_migrations.py` `0008` downgrade/upgrade roundtrip, `test_stage9_security_hardening.py`, `test_stage10_release_readiness.py`). *Note: external Vercel Queues publish calls and Vercel Blob network I/O remain mocked in unit tests.*
  - **Ruff (`check` + `format --check`):** `All checks passed!`; `122 files already formatted`.
  - **Bandit:** `No issues identified.` (`16300` lines scanned; `0` High/Medium findings, `3` Low informational).
  - **Mypy:** `Success: no issues found in 98 source files`.
  - **`pip-audit`:** `No known vulnerabilities found`.
  - **Frontend (`cloudpulse-frontend-check`):** Production Next.js build + `tsc --noEmit` + `eslint .` + `npm audit --omit=dev` (`found 0 vulnerabilities`).
- **Docker Compose & ARQ Worker Preservation (Task 10):**
  - `docker compose config -q` exited `0`; all 6 containers healthy/up (`postgres`, `redis`, `minio`, `backend`, `worker`, `frontend`).
  - `cloudpulse-worker` logs confirm active ARQ listener (`Starting worker for 2 functions: ping_task, process_billing_import`) and successful real E2E job completions (`rows_inserted: 2` and `20`, `reconciliation_delta: "0.000000"`).
- **Backup & Restore Integrity Drill:**
  - `./scripts/backup_and_restore.sh` produced `/tmp/cloudpulse-backups/cloudpulse-20261215T170225Z.dump` (`1.2M`, SHA-256 verified), restored cleanly to isolated `cloudpulse_restore_verify` (`26` orgs, `23` users, `967` canonical records, **`19`** `FORCE RLS` tables, Alembic `20261215_0008`), and dropped the temp DB safely.
- **Secret Scan (`gitleaks`):** `gitleaks detect --source . --no-git --config .gitleaks.toml` scanned `2.85 MB` in `88.5ms` with **`no leaks found`**.
- **Playwright E2E (`cd e2e && npx playwright test`):** **`5 passed (7.0s)`** (including `stage11-blob-auth.spec.ts` CSRF/`401` enforcement and full UI workflows).
- **Zero Cloud/Staging Mutation Confirmed (Task 12):**
  - `git branch -a` confirms `main` remains untouched at `2b5e5c7` and `stage-11-serverless-compat` carries uncommitted audit/compatibility changes.
  - Read-only checks on Railway (`cloudpulse-staging` with `Postgres` and `Redis` services) and Vercel (`cloudpulse-staging` frontend project) confirm existing staging infrastructure and data were untouched.

---

## 8. Required Remediation Before Re-Auditing for Controlled Validation

1. **Fix `reconcile-stale` HTTP Method & Cron Secret Compatibility (Defect #1):**
   - Support **`GET`** on `/api/v1/internal/ingestion/reconcile-stale` (either adding `@internal_router.get("/reconcile-stale")` or switching the route decorator alongside `POST` if manual triggers use `POST`).
   - Support Vercel's standard **`CRON_SECRET`** environment variable in [`config.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/config.py#L105) / [`router.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/router.py#L109) (e.g., accept `CRON_SECRET` or `INTERNAL_CRON_SECRET` consistently with the `>= 32`-char secret validator and `Authorization: Bearer ...` / `X-Cron-Secret`).
   - Add regression tests in `tests/test_stage11_serverless_compat.py` verifying `GET /api/v1/internal/ingestion/reconcile-stale` with `Authorization: Bearer <CRON_SECRET>`.
2. **Wire `blob_timeout_seconds` into `VercelBlobStorageBackend` (Defect #2) & Credential Refresh Hygiene:**
   - Pass explicit request timeout (matching `self._timeout_seconds`) or wrap `blob_sync` calls consistently with documented error/retry handling, and pass token/store credentials cleanly rather than relying on write-once `os.environ` population.
3. **Then Run Controlled Provider Validation:**
   - Only after fixes #1 and #2 pass verification should an authorized single-project Vercel build test validate `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` acceptance (`825.29 MiB` bundle on Hobby) alongside live Neon Free, Upstash `rediss://`, Private Vercel Blob, and Vercel Queues smoke checks (`ENABLE_PUBLIC_DEMO=false`).
