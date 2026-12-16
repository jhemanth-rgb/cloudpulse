# CLOUDPULSE Background Jobs & Queue Architecture

CLOUDPULSE decouples upload lifecycle state (`billing_import_jobs`) from transport (`JOB_RUNNER_MODE`) so asynchronous container workers and serverless Hobby deployments share identical validation, deduplication, RLS scoping, and observability.

---

## 1. Provider Evaluation (Zero-Cost Constraint)

| Candidate Architecture | Evaluation Result | Reason |
|---|---|---|
| **Vercel Queues Push Subscribers (`vercel_queue`)** | **Unavailable on current Hobby team** | Top-level `"subscribers"` in `vercel.json` is rejected by `POST /v13/deployments` with `403: Subscribers are not enabled for this team.` Furthermore, `services.backend` with `framework: "fastapi"` builds only `app.main:app` (`/fastapi`) and ignores `[[tool.vercel.subscribers]]` and function `triggers`. |
| **Upstash Redis ARQ Polling Worker** | **Rejected for deployed Hobby** | An idle ARQ worker polls Redis repeatedly, which would exhaust Upstash Free's `500,000` commands/month limit and requires an always-on host outside Vercel Functions. **(Preserved for local Docker Compose `cloudpulse-worker`!)** |
| **GitHub Actions Scheduled Worker** | **Not selected** | Free cron workflows exhibit 5–30+ minute queue jitter (unsuitable for interactive uploads), and require storing live Neon/Blob credentials inside GitHub Actions runners. |
| **PostgreSQL-Backed Durable Job State + Request-Driven Execution (`db_durable`)** | **Selected for Vercel Hobby Preview** | Runs inside FastAPI (`maxDuration: 300s`, 2 GB RAM) with durable Neon `billing_import_jobs` state, atomic PostgreSQL claim locking, bounded retries, dead-letter tracking, manual retry endpoint, daily cron stale reconciliation, and **0 idle Upstash Redis commands**. |

---

## 2. How `db_durable` + ARQ Work Together

### Job Lifecycle (`billing_import_jobs`)
1. **Durable Enqueue (`POST /api/v1/ingestion/uploads/complete`):**
   - Verifies staged object existence (`head_object`) and bounds.
   - Commits `BillingImportJob` (`status="queued"`) with durable `data_completeness_flags.dispatch` metadata (`staging_key`, `original_filename`, `provider_hint`, `uploaded_by`, `attempt_count`, `max_attempts`, `dead_letter=False`, `retryable=True`) and an `ingestion.queued` audit log entry **before** execution starts.
2. **Atomic Claim (`claim_import_job_for_execution`):**
   - Executes `UPDATE billing_import_jobs SET status = 'validating', started_at = COALESCE(started_at, now()), completed_at = NULL, error_detail = NULL WHERE id = :job_id AND organization_id = :org_id AND status IN ('queued', 'failed') RETURNING id` under `FORCE RLS`.
   - Prevents duplicate concurrent execution if retried or triggered twice simultaneously.
3. **Bounded Retries & Dead-Letter Handling:**
   - `DbDurableIngestionDispatcher` runs `execute_billing_import_job` up to `vercel_queue_max_attempts` (default `3`) with bounded exponential backoff on `TransientIngestionExecutionError` (`ingestion_timeout_seconds=180s` < Vercel `maxDuration=300s`).
   - **Permanent validation failures (`UploadValidationError`):** Immediately marks `status="failed"`, sets `dead_letter=True, retryable=False`, records audit event `ingestion.failed`, and deletes the malformed staging blob to protect Blob free quota.
   - **Exhausted transient/timeout failures:** Marks `status="failed"`, sets `dead_letter=True, retryable=True`, records `ingestion.dead_lettered`, and **preserves the staging object** so the user can trigger manual retry once recovered.
4. **Manual Retry (`POST /api/v1/ingestion/jobs/{job_id}/retry`):**
   - Protected by RBAC `uploads:create` + tenant RLS + demo guard (`403`).
   - Verifies `status == "failed"`, `retryable is True`, and staging object presence in Blob/S3 (`409`/`400`/`404` otherwise), increments `manual_retry_count`, audits `ingestion.retried`, and re-dispatches.
5. **Stale Job Reconciliation (`0 2 * * *` -> `/api/v1/internal/ingestion/reconcile-stale`):**
   - Secured by constant-time `CRON_SECRET` comparison (`403` otherwise).
   - Uses `ingestion_list_stale_jobs(:cutoff)` across tenants, marks stuck jobs `failed` with `reconciled_stale=True, dead_letter=True, retryable=True` under RLS, and writes `ingestion.reconciled_stale` audit events.

---

## 3. Constraints of `db_durable`

- **Single-invocation wall-clock ceiling:** Jobs in `db_durable` execute within the `complete` or `retry` HTTP request boundary (`ingestion_timeout_seconds = 180s`, Vercel Lambda `maxDuration = 300s`). Uploads taking >3 minutes (multi-million-row raw CSVs) require switching `JOB_RUNNER_MODE=arq` with dedicated container workers or Vercel Pro/Queues once enabled.
- **Daily Hobby Cron cadence:** Vercel Hobby supports once-daily cron schedules (`0 2 * * *`), so automated stale-job sweeping runs nightly rather than sub-minute (interactive recovery uses manual **Retry** on `/imports`).
