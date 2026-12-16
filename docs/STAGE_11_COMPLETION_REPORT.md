# CLOUDPULSE — Stage 11 Completion Report: Zero-Cost Serverless Compatibility

**Date:** December 15, 2026  
**Branch:** `stage-11-serverless-compat` (branched cleanly from working baseline on `main` @ `2b5e5c7`, preserving `main` untouched)  
**Scope:** Local implementation and verification of Vercel Hobby serverless compatibility per [ZERO_COST_MIGRATION_IMPLEMENTATION_PLAN.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/ZERO_COST_MIGRATION_IMPLEMENTATION_PLAN.md). Zero cloud deployments, zero account/billing changes, zero external migrations, and zero Railway deletions executed.

---

## 1. Implementation Summary

### Task 1 — Vercel Backend Entrypoint & Bundle Optimization
- Created [`backend/vercel.json`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/vercel.json) configuring `"maxDuration": 300` and `"excludeFiles": "tests/**"` for both `"app/main.py"` and `"app/worker/vercel_subscriber.py"`, plus a `1x/day` Hobby Cron targeting `/api/v1/internal/ingestion/reconcile-stale` (`0 2 * * *`).
- Created [`backend/.vercelignore`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/.vercelignore) excluding `tests/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `__pycache__/`, `Dockerfile`, `entrypoint.sh`, `.env*`, and `*.md` from Vercel deployment uploads.
- Preserved `[tool.vercel]` (`entrypoint = "app.main:app"`, `[[tool.vercel.subscribers]]` `app.worker.vercel_subscriber`), ASGI FastAPI app, cookies/CSRF/RBAC/security middleware, and `[project.optional-dependencies].dev` isolation in [`backend/pyproject.toml`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/pyproject.toml).

### Task 2 — Upstash-Compatible Serverless Redis Lifecycle & `SCAN`
- Updated [`backend/app/modules/ingestion/pipeline.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/pipeline.py#L472-L485): replaced blocking `redis.keys(...)` with non-blocking cursor `redis.scan_iter(match=f"cp:v1:org:{organization_id}:*", count=100)` and sanitized `error_type` logging.
- Updated [`backend/app/core/config.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/config.py#L51-L108): added `redis_health_check_interval` and `effective_redis_health_check_interval` (auto `0` when `job_runner_mode == "vercel_queue"` to eliminate idle `PING` quota burn; `30` in `arq` mode).
- Updated [`backend/app/core/redis.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/redis.py): tracked async Redis clients per active running event loop via `WeakKeyDictionary` + lock so multi-loop serverless invocations never reuse closed-loop transports, while preserving Priority 1 fail-closed `503 AUTH_REVOCATION_UNAVAILABLE` revocation checks and rate-limiter error classification.

### Task 3 — Vercel Queues Integration & Stale-Job Reconciliation
- Preserved the dual dispatcher (`JOB_RUNNER_MODE=arq` locally vs `JOB_RUNNER_MODE=vercel_queue`), PostgreSQL `BillingImportJob` outbox, SHA-256 deduplication, open-month replacement, and `RetryAfter` semantics.
- Created Alembic migration [`20261215_0008_stage11_stale_job_reconcile_fn.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/alembic/versions/20261215_0008_stage11_stale_job_reconcile_fn.py) adding `SECURITY DEFINER` helper `ingestion_list_stale_jobs(p_cutoff TIMESTAMPTZ)` (scoped strictly to stale non-terminal jobs, with explicit `GRANT EXECUTE` to `cloudpulse_app`).
- Implemented `reconcile_stale_jobs()` ([ingestion/service.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/service.py#L131-L176)) and `POST /api/v1/internal/ingestion/reconcile-stale` ([ingestion/router.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/router.py#L91-L115), wired into [`main.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/main.py)), failing closed (`503 INTERNAL_CRON_UNCONFIGURED` if unset, `403` on secret mismatch via `secrets.compare_digest`) and updating stale jobs per-tenant under `SET LOCAL` + `FORCE ROW LEVEL SECURITY` with audit logging (`ingestion.reconciled_stale`). Excluded `/api/v1/internal/*` from BFF `ALLOWED_PATH_RE`.

### Task 4 — Private Vercel Blob BFF Client-Token Upload Flow
- Installed `"@vercel/blob": "2.3.2"` cleanly in [`frontend/package.json`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/package.json) (zero `npm audit --omit=dev` high/critical vulnerabilities; avoiding `2.4.1`'s vulnerable `zod` dependency).
- Added FastAPI endpoint `POST /api/v1/ingestion/uploads/authorize-client` ([ingestion/router.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/router.py#L49-L58), [`AuthorizeClientUploadResponse`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/schemas.py#L25-L31)), enforcing JWT auth, fail-closed Redis check, `uploads:create` RBAC, presign hourly rate limit, non-demo session enforcement, file size/extension validation, and deterministic tenant-scoped key generation.
- Extracted shared BFF session/CSRF/Origin helpers into [`frontend/src/lib/bff-auth.ts`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/src/lib/bff-auth.ts) used by both [`[...path]/route.ts`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/src/app/api/bff/%5B...path%5D/route.ts) and new [`blob-upload/route.ts`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/src/app/api/bff/v1/ingestion/blob-upload/route.ts).
- [`blob-upload/route.ts`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/src/app/api/bff/v1/ingestion/blob-upload/route.ts) verifies CSRF + Origin, calls `/api/v1/ingestion/uploads/authorize-client`, checks `BLOB_READ_WRITE_TOKEN` server-side (`503 BLOB_STORAGE_UNCONFIGURED` if absent), and generates a short-lived (5-minute) single-pathname client token via `generateClientTokenFromReadWriteToken` locked strictly to `orgs/{org_id}/staging/{upload_id}/{safe_name}`, allowed MIME type, and `max_upload_bytes`.
- Updated [`frontend/src/app/imports/page.tsx`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/src/app/imports/page.tsx) to transparently fall back to `@vercel/blob/client` `put(..., { access: "private", token: client_token })` when `/uploads/presign` returns `501 PRESIGNED_URL_UNSUPPORTED`, keeping local MinIO / production S3 presigned `PUT` unchanged.

### Task 5 — Serverless SQLAlchemy Engine & RLS Lifecycle
- Preserved `NullPool` (`DB_USE_NULL_POOL`), Neon `-pooler` `statement_cache_size=0` normalization, separate `MIGRATION_DATABASE_URL` DDL path, and `SET LOCAL` tenant isolation across separate `asyncio.run` event loops ([`test_stage11_serverless_compat.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/tests/test_stage11_serverless_compat.py)).

---

## 2. Critical Verification Gate Results

1. **Vercel Large Functions Beta Eligibility (Official Documentation):**
   - Verified via Vercel documentation: standard uncompressed Python limit is **`500 MB`**; **Large Functions (Public Beta)** supports **`5 GB`** on Fluid Compute via `VERCEL_SUPPORT_LARGE_FUNCTIONS=1`. Plan-table docs list `500 MB / 5 GB` on Hobby, Pro, and Enterprise, while Python deployment docs reference enabling Large Functions in Pro/Enterprise team settings alongside automatic enrollment for new projects. **Hobby acceptance remains unverified until an authorized deploy runs.**
2. **Measured Deployable Python Bundle Size (`cloudpulse-backend` container):**
   - Runtime `[project.dependencies]` (`77` packages, excluding `[dev]` extras): **`824.64 MiB`**
   - Application source (`app/`, excluding `__pycache__`): **`0.65 MiB`** (`alembic/`: `0.07 MiB`, excluded from function handler runtime)
   - **Total deployable Python runtime footprint:** **`825.29 MiB`** (`~865.4 MB` / `0.81 GiB`) — **fails `500 MB` GA cap by `~365 MB`**, fits **`16.1%`** of `5 GB` Large Functions Beta.
3. **Local Vercel Config Validation:**
   - Verified valid JSON/TOML syntax across `backend/vercel.json`, `frontend/vercel.json`, and `backend/pyproject.toml` `[tool.vercel]`, plus clean Next.js `npm run build` including `@vercel/blob` client/server routes.
4. **Live Cloud Deployment Claim Policy:**
   - **NOT verified against live Vercel, Neon, Upstash, or Vercel Blob clouds** because provisioning/deployments are explicitly prohibited in this stage.

---

## 3. Automated Test & Security Verification Results

All checks executed locally against running Docker Compose (`postgres:16`, `redis:7`, `minio`, `backend`, `worker`, `frontend`) after final Stage 11 edits:

- **`./scripts/verify_stack.sh`** (exit `0`):
  - **Backend Pytest (`ENVIRONMENT=test`):** **`59 passed in 13.86s`** (including `tests/test_stage11_serverless_compat.py`, `test_migrations.py` `0008` downgrade/upgrade roundtrip, `test_deployment_readiness.py`, `test_persistent_staging.py`, `test_queue_dispatch.py`, `test_auth_redis_resilience.py`, and all Stages 3–10 suites). Note: Vercel Queue HTTP sends and `vercel.blob.sync` calls remain mocked locally.
  - **Ruff:** `All checks passed!`; `ruff format --check`: `122 files already formatted`.
  - **Bandit:** `No issues identified.` (`16300` lines scanned).
  - **Mypy:** `Success: no issues found in 98 source files`.
  - **`pip-audit`:** `No known vulnerabilities found`.
  - **Frontend (`cloudpulse-frontend-check`):** Next.js production build + `npx tsc --noEmit` + `npm run lint` + `npm audit --omit=dev --audit-level=high` (`found 0 vulnerabilities`).
- **Docker Compose config:** `docker compose config -q` exited `0`.
- **Backup & Restore verification:** `./scripts/backup_and_restore.sh` dumped `1.1M`, restored into isolated `cloudpulse_restore_verify` (`25` orgs, `22` users, `947` rows, `19` `FORCE RLS` tables, Alembic `20261215_0008`), and dropped the temp DB cleanly.
- **Secret scan:** `gitleaks detect --source . --no-git --config .gitleaks.toml` scanned `2.84 MB` with **`no leaks found`**.
- **Playwright E2E (`cd e2e && npx playwright test`):** **`5 passed (7.9s)`** (`stage11-blob-auth.spec.ts` verifying BFF CSRF & unauthenticated `401` on `/api/bff/v1/ingestion/blob-upload`, plus all 4 Stage 8 journeys).

---

## 4. Remaining Deployment Blockers & Rollback

- **Remaining Blockers Before Live Hobby Cutover:**
  1. **Vercel Hobby Large Functions Beta gate:** Must empirically verify via an authorized `backend/` test deploy that Vercel Hobby accepts the `825.29 MiB` Python bundle via `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` without requiring a Pro account.
  2. **Live External Service Verification:** End-to-end execution against live **Neon Free** (`bootstrap_roles.py` under `neondb_owner`, `0008` migration, 5m scale-to-zero reconnects), **Upstash Free** (`rediss://`), **Private Vercel Blob** (`clientToken` browser upload + `stream_blob` download), and **Vercel Queues** push callbacks (`INTERNAL_CRON_SECRET` cron trigger) remains unverified until authorized.
  3. **Railway Trial Expiry & Non-Commercial Cap:** Existing Railway trial (`95.8%` elapsed) remains untouched for rollback; Hobby deployment stays strictly restricted to non-commercial recruiter demonstration (`ENABLE_PUBLIC_DEMO=false` until live security gates pass).
- **Rollback Instructions:**
  - Code rollback: `git checkout main` cleanly returns to committed `2b5e5c7` baseline (`stage-11-serverless-compat` isolates all Stage 11/Priorities work separately).
  - Infrastructure rollback: No cloud resources were altered; Railway staging resources and Vercel frontend deployment remain intact.
