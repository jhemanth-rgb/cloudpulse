# CLOUDPULSE — Queue Dispatch Architecture (ARQ & Vercel Queues)

**Date:** December 15, 2026  
**Baseline:** `main` (`2b5e5c7`) + Priority 1 (Redis Fail-Closed Auth) + Priority 2 (`JOB_RUNNER_MODE` Queue Adapter)  
**Scope:** Provider-independent asynchronous billing import dispatch supporting Redis-backed ARQ (local/container environments) and Vercel Queues (`vercel-queue` Python SDK) without duplicating ingestion logic.

---

## 1. Architecture Overview

Both runtime modes trigger the exact same billing ingestion pipeline and transactional PostgreSQL RLS guarantees:

```text
POST /api/v1/ingestion/uploads/complete
  ├── Validate upload object, size, magic-safe extension & org ownership
  ├── Commit BillingImportJob(status="queued") + AuditLog under SET LOCAL RLS
  └── get_ingestion_dispatcher().dispatch_billing_import(BillingImportDispatchPayload)
        │
        ├── JOB_RUNNER_MODE=arq (Default Local / Container Worker)
        │     └── ArqIngestionDispatcher
        │           └── arq enqueue_job("process_billing_import", ..., _job_id=f"billing-import:{job_id}")
        │                 └── app.worker.main.process_billing_import(...)
        │                       └── execute_billing_import_job(...) ──► run_ingestion_job(...)
        │
        └── JOB_RUNNER_MODE=vercel_queue (Serverless Push Worker on Vercel)
              └── VercelQueueIngestionDispatcher
                    └── vercel.queue.send(topic, payload, idempotency_key=f"billing-import:{job_id}")
                          └── app.worker.vercel_subscriber.handle_vercel_billing_import(message)
                                └── execute_billing_import_job(...) ──► run_ingestion_job(...)
```

### Design Principle: Zero Business-Logic Duplication

All parsing (Polars/DuckDB), FOCUS normalization, SHA-256 duplicate checks, atomic open-month replacement, and PostgreSQL partition writes stay exclusively inside [`run_ingestion_job`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/pipeline.py). Both ARQ and Vercel Queues invoke [`execute_billing_import_job`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/queue_contract.py), which enforces an execution timeout (`settings.ingestion_timeout_seconds`, bounded within Vercel's `300s` limit) and uniform error classification inside `worker_db_session()`.

---

## 2. Configuration

Configured in [`Settings`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/config.py):

| Variable | Type / Allowed Values | Default | Purpose |
| :--- | :--- | :--- | :--- |
| `JOB_RUNNER_MODE` | `"arq"` \| `"vercel_queue"` | `"arq"` | Selects dispatcher returned by `get_ingestion_dispatcher()`. |
| `VERCEL_QUEUE_TOPIC` | `str` | `"billing-imports"` | Topic name used by `vercel.queue.send` and `@subscribe`. |
| `VERCEL_QUEUE_MAX_ATTEMPTS` | `int` (`>= 1`) | `3` | Maximum delivery attempts advertised to `@subscribe` and passed to `execute_billing_import_job`. |
| `VERCEL_QUEUE_RETRY_AFTER_SECONDS` | `int` (`>= 1`) | `30` | Base retry backoff in seconds (`min(300, base * delivery_count)`). |
| `INGESTION_TIMEOUT_SECONDS` | `int` | `180` | Per-attempt `asyncio.wait_for` ceiling protecting serverless/worker runtimes. |

Vercel Python runtime subscriber discovery is configured in [`backend/pyproject.toml`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/pyproject.toml):

```toml
[tool.vercel]
entrypoint = "app.main:app"

[[tool.vercel.subscribers]]
entrypoint = "app.worker.vercel_subscriber"
```

Verified installed package version inside container images: **`vercel-queue==0.11.4`**.

---

## 3. Queue Implementations

### 3.1 ARQ (`JOB_RUNNER_MODE=arq`)

- **Dispatcher:** [`ArqIngestionDispatcher`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/dispatcher.py) connects using `RedisSettings.from_dsn(settings.redis_url)`, enqueues `"process_billing_import"` with deterministic `_job_id=f"billing-import:{payload.job_id}"`, closes cleanly via `aclose()`/`close()`, and maps broker errors to `QueueDispatchError`.
- **Worker Entrypoint:** [`app/worker/main.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/worker/main.py) keeps `WorkerSettings` (`functions = [ping_task, process_billing_import]`, `max_tries = 3`, `job_timeout = get_settings().ingestion_timeout_seconds` (`180s` default)), validating incoming arguments via `BillingImportDispatchPayload` and calling `execute_billing_import_job(..., attempt=job_try, max_attempts=3)`.

### 3.2 Vercel Queues (`JOB_RUNNER_MODE=vercel_queue`)

- **Dispatcher:** [`VercelQueueIngestionDispatcher`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/dispatcher.py) calls `await vercel.queue.send(settings.vercel_queue_topic, payload.model_dump(mode="json"), idempotency_key=f"billing-import:{payload.job_id}", headers={"x-organization-id": str(payload.organization_id)})`.
- **Idempotent Dispatch:** `DuplicateIdempotencyKeyError` from `vercel-queue` is handled idempotently and returns `idempotency_key`. Any `QueueError` or transport failure raises `QueueDispatchError`.
- **Subscriber Entrypoint:** [`handle_vercel_billing_import`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/worker/vercel_subscriber.py) is decorated with `@subscribe(topic=_settings.vercel_queue_topic, retry_after=_settings.vercel_queue_retry_after_seconds, max_attempts=_settings.vercel_queue_max_attempts)` accepting `Message[dict[str, Any]]`.

---

## 4. Retry, Idempotency & Failure Semantics

| Failure / Delivery Event | ARQ Behavior | Vercel Queues Behavior | Database / Row Guarantee |
| :--- | :--- | :--- | :--- |
| **Upload dispatch failure** (`/uploads/complete`) | Re-establishes `set_tenant_context`, marks job `failed` with sanitized error class name, returns **HTTP `503 QUEUE_UNAVAILABLE`**. | Same (`503 QUEUE_UNAVAILABLE`). | Prevents stuck `queued` jobs; no sensitive broker URLs leaked. |
| **Duplicate enqueue / delivery** | ARQ deduplicates by `_job_id=billing-import:{job_id}`; re-run hits pipeline SHA-256 / `duplicate_skipped` guard. | `DuplicateIdempotencyKeyError` caught on publish; redeliveries (`delivery_count > 1`) hit existing DB `duplicate_skipped` & open-month replacement guards. | Zero duplicate `canonical_cost_records` rows (`idempotency_hash` + file fingerprint). |
| **Permanent `UploadValidationError` or `ValueError` (org/job mismatch)** | Returns structured failure result cleanly without retry loop. | Returns `None` cleanly (acknowledges message; no wasted retries). | Job remains `failed` with validation error code or untouched if cross-tenant. |
| **Transient error or execution timeout** (`attempt < max_attempts`) | Raises `TransientIngestionExecutionError` so ARQ retries up to `max_tries = 3`. | Raises `RetryAfter(delay=min(300, base * delivery_count))` while `delivery_count < max_attempts`. | Rollback uncommitted partial batch; `worker_db_session()` releases cleanly. |
| **Exhausted attempts** (`attempt >= max_attempts`) | Terminates `failed` cleanly without infinite retry. | Returns terminal failure status without re-raising `RetryAfter`. | Job marked `failed` cleanly under tenant RLS. |

---

## 5. Security Boundaries

1. **Strict Payload Contract ([`BillingImportDispatchPayload`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/queue_contract.py)):**
   - Enforces valid UUIDs for `organization_id`, `job_id`, and optional `uploaded_by`.
   - Sanitizes `original_filename` via `sanitize_filename()` and allowlisted format validation (`.csv`, `.csv.gz`, `.parquet` only).
   - Rejects path traversal (`..` segments) and requires `staging_key` to start strictly with `orgs/{organization_id}/staging/` — cross-tenant staging keys cannot pass validation.
   - Restricts `provider_hint` to `"auto" | "aws" | "azure" | "gcp" | "focus"`.
   - Invalid/tampered subscriber messages raise `ValidationError` and are dropped immediately (`vercel_queue_invalid_payload_dropped`) without retry or storage access.
2. **Authenticated Dispatch:** `/api/v1/ingestion/uploads/complete` requires verified JWT/tenant RBAC (`uploads:create`) and verifies S3 object prefix ownership before publishing any message. Queue messages do not grant arbitrary function execution (fixed `process_billing_import` / single `handle_vercel_billing_import` topic handler).
3. **PostgreSQL RLS Preservation:**
   - Every worker DB execution runs inside `worker_db_session()` -> `run_ingestion_job()` which applies `SET LOCAL app.current_organization_id` via `set_tenant_context(...)` under `FORCE ROW LEVEL SECURITY`.
   - A cross-tenant message referencing Organization A's `job_id` under Organization B's context returns `None` from RLS-scoped `repository.get_import_job(...)` and exits permanently at `ingestion_job_terminal_boundary`.
   - Dispatch failure recovery in [`complete_upload`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/service.py) explicitly restores `await set_tenant_context(session, tenant.organization_id)` after the prior commit before marking the job `failed`.
4. **Secret Hygiene:** Structured logs log `job_id`, `organization_id`, `delivery_count`, and `error_type=type(exc).__name__` only; Redis/Vercel tokens and DSNs are never logged.

---

## 6. Known Deployment Limitations

- **Vercel Deployment Not Yet Executed:** Live `vercel-queue` message routing, OIDC/queue header verification, and `vercel deploy` behavior on Vercel Hobby are **not verified in the cloud** until an authorized Vercel backend deployment is executed. Local automated tests (`backend/tests/test_queue_dispatch.py`) validate subscriber handlers against real PostgreSQL RLS + MinIO + Polars while mocking `vercel.queue.send` network calls.
- **Bundle Size Dependency:** Deploying FastAPI + Polars + DuckDB + StatsForecast on Vercel still depends on Vercel **Large Functions Public Beta** (`5 GB` uncompressed image cap vs `250 MB` standard Hobby limit) or dependency slimming.
- **Commercial License Restriction:** Vercel Hobby prohibits commercial SaaS operation (`VERCEL_HOBBY_FEASIBILITY_AUDIT.md`). Containers + ARQ (`JOB_RUNNER_MODE=arq`) remain the supported production deployment architecture.

---

## 7. Local Development Instructions

Local Docker Compose runs Redis + ARQ by default (`JOB_RUNNER_MODE=arq`):

```bash
# Default local stack (PostgreSQL 16 + Redis 7 + MinIO + FastAPI + ARQ worker + Next.js)
docker compose up -d --build

# Run full backend + frontend security, lint, type & regression verification
./scripts/verify_stack.sh

# Run Playwright E2E suite (4/4 tests)
cd e2e && npx playwright test
```

To verify `vercel_queue` mode in isolated tests without touching cloud resources:

```bash
docker compose exec -T backend pytest -v tests/test_queue_dispatch.py
```
