# CLOUDPULSE — Deployment Architecture & Production Readiness (Priority 4)

**Date:** December 15, 2026  
**Baseline:** `main` (`2b5e5c7`) + Priorities 1–3 (Redis Fail-Closed Auth, Dual Queue Dispatcher, Neon PgBouncer + Private Vercel Blob Adapters)  
**Status:** Architecture & local operational readiness verified; **no live cloud provisioning or external deployments executed**.

---

## 1. Executive Architecture Decision

CLOUDPULSE uses an **immutable Next.js + BFF edge frontend on Vercel** paired with a **containerized FastAPI backend and ARQ worker on a `>= 2 GiB` container runtime** (**Google Cloud Run Service + Cloud Run Jobs** as the primary portable cloud topology, with **Railway Pro / dedicated containers** as the equivalent paid container option), backed by **Neon PostgreSQL Free / Managed PostgreSQL 16 (`FORCE ROW LEVEL SECURITY`)**, **Upstash Redis Free / Managed TLS Redis (`rediss://`)**, and **Private S3-compatible Object Storage (S3/Cloudflare R2) or Private Vercel Blob**.

### Why Containers (`>= 2 GiB` RAM) Beat Python Serverless for CLOUDPULSE Core
1. **Verified Dependency Footprint:** Measured inside the rebuilt `cloudpulse-backend` image (`importlib.metadata` BFS excluding `[dev]` tools):
   - **`77` runtime packages:** **`824.64 MiB`** uncompressed dependencies + **`0.64 MiB`** application source = **`825.28 MiB`** total runtime code footprint (`polars`, `scipy`, `pyarrow`, `pandas`, `numpy`, `statsmodels`/`statsforecast`, `duckdb`).
   - Exceeds Vercel Python's **`500 MB`** standard uncompressed function bundle limit by **`~325 MiB`**. Running on Vercel Python strictly depends on **Large Functions (`5 GB` Public Beta)** — not GA.
2. **Real Execution & Worker Profile:** Container RSS is `~409 MiB` (`uvicorn`) + `~304 MiB` (`arq`) before Polars/DuckDB/StatsForecast peak allocation (`~288 MiB`). Running FastAPI inside Docker on Cloud Run (`2 GiB RAM / 1 vCPU`, `1.74 GB` full image or smaller `INSTALL_EXTRAS=none` production build) removes serverless bundle uncertainty, supports up to 60m HTTP / 24h job timeouts cleanly, and keeps **direct S3/R2 browser presigned PUT/GET URLs** working without BFF rewrites.
3. **Preserved Serverless Optionality:** Priority 2 (`JOB_RUNNER_MODE=vercel_queue`) and Priority 3 (`STORAGE_BACKEND=vercel_blob`, `DB_USE_NULL_POOL=true`) remain cleanly supported behind configuration flags without altering business logic or forcing lock-in.

---

## 2. Platform Comparison Matrix (Official Current Documentation)

| Criterion | Option A: Vercel Frontend + Vercel Python Backend + Vercel Queues | Option B: Vercel Frontend + Google Cloud Run Service & Cloud Run Job (`--burst`) **(Recommended)** | Option C: Vercel Frontend + Container PaaS (Railway Hobby/Pro, Render, Fly) |
| :--- | :--- | :--- | :--- |
| **Bundle / Image Limit** | **`500 MB`** Python GA; **`5 GB`** via **Large Functions (Public Beta)** (`825.28 MiB` fails standard limit) | No hard bundle cap (OCI streamed; Watch **Artifact Registry `0.5 GiB`** free cap vs compressed `~380 MB` or host on `ghcr.io`) | Railway: builds from Dockerfile cleanly; Render: standard OCI |
| **Execution Time & RAM** | Hobby: fixed **`2 GB`**, **`300s`** max; Pro: **`1800s`**, up to `4+ GB` | Configurable **`2 GiB` / `1 vCPU`** (Services `<= 60m`; Jobs `<= 24h`) | Railway Hobby: per-second up to `48 GB`, **`$5/mo` min credit** burns 24/7 for idle RAM; Render Free **`512 MiB`** OOMs (`$7+/mo` starter/worker) |
| **Background Workers** | No persistent loop; requires **`vercel-queue` (Beta)** push subscriber | **Cloud Run Jobs (`arq ... --burst`)** exits cleanly after `zcard == 0` with full ARQ retries | Dedicated persistent `arq` worker (`infrastructure/railway/worker.toml` verified) |
| **Queue Delivery & Retries** | `vercel-queue` at-least-once push + `RetryAfter` (`max_attempts=3`) | Redis ARQ (`max_tries=3`) + Postgres outbox durability (`BillingImportJob`) | Continuous Redis ARQ worker (`poll_delay=0.5s`, zero idle polling issue when fixed monthly budget allows) |
| **Neon / Upstash / Blob Connectivity** | Public TLS (`-pooler` + `NullPool`, `rediss://`, `vercel-blob`) | Public TLS (`-pooler` or direct, `rediss://`, **S3/R2 presign + private Blob**); avoid `$15+/mo` VPC Connectors | Public TLS or private VPC (`Railway Postgres`/`Redis`/`S3`) |
| **Persistent Disk** | None (ephemeral `/tmp`) | Ephemeral memory-backed tmpfs (stateless containers; files in S3/Blob) | Ephemeral containers; managed DB volumes separate |
| **Env Vars & Secrets** | Vercel encrypted env + OIDC | GCP **Secret Manager** mounted cleanly into `api-service.yaml` / `worker-job.yaml` | Platform encrypted service variables |
| **Healthchecks & Shutdown** | Managed Fluid invocation lifecycle | `startupProbe` / `livenessProbe` on `/health` (`PORT=8080`), `--timeout-graceful-shutdown 25` on `SIGTERM` | Railway `healthcheckPath = "/ready"`, `ON_FAILURE` restarts |
| **Deploy & Rollback** | Instant atomic deployment alias promotion/rollback | Traffic-splitting Cloud Run Revisions (instant 100% rollback) | Railway single-click deployment rollback |
| **Free Quotas & Overage Behavior** | Hobby: `4 CPU-hr/mo`, `360 GB-hr`, `1M` Queue ops -> **hard pause (`503`)**, zero auto-charge | Always Free: `180k` vCPU-s + `360k` GiB-s (Svc), `240k` vCPU-s + `450k` GiB-s (Jobs), **`1 GiB/mo` egress** -> **auto-bills overages**; Spend Caps have multi-min lag | Railway Trial expires (`30d / $5`); post-trial Free (`0.5 GB`, `1` project) OOMs; Hobby `$5/mo` minimum bills overages |
| **Commercial SaaS Permitted?** | **Hobby: NO (strictly personal/non-commercial). Pro (`$20/seat/mo` + usage): YES** | **YES** (commercial Blaze/PAYG billing) | **Railway Hobby/Pro (`$5–$20+/mo`), Render Paid, Vercel Pro: YES** |

---

## 3. Separate Conclusions: Non-Commercial vs Commercial Use

### 3.1 Non-Commercial Portfolio Staging / Recruiter Demo (`$0` Subscription Priority)
- **Strict ₹0 / Cardless Ceiling:** Only **Vercel Hobby (Frontend + `Large Functions` Beta Backend + `vercel-queue` Beta + Private `Vercel Blob`) + Neon Postgres Free + Upstash Redis Free** guarantees mathematically **zero billing risk** without a credit card, **subject to three explicit compromises**: (a) reliance on Vercel Public Beta features, (b) `4 CPU-hour/mo` rolling deployment pause (`503`), and (c) adding a browser `@vercel/blob/client` token route or `<= 4.5 MB` upload proxy if migrating uploads off S3.
- **Technical Best Low/Zero-Cost Staging (Card Accepted + Budget Safeguards):** **Vercel Hobby Frontend + Google Cloud Run (`us-central1`, `minScale=0`, `maxScale=1`, `2 GiB` / `1 vCPU`) + Cloud Run Job (`arq --burst`) + Neon Postgres Free + Upstash Redis Free + Private S3/R2**. Requires a GCP billing card + Cloud Run Spend Cap + `max-instances=1`, keeps full Docker + S3 presigned URLs + ARQ working without beta serverless constraints, and operates inside Always Free quotas under recruiter-demo load (`< 2%` compute, subject to `1 GiB/mo` NA egress).

### 3.2 Commercial Multi-Tenant Production SaaS
- **Vercel Hobby, Neon Free (`1 GB`, `5 min` scale-to-zero), Upstash Free (`500k` cmds), and Railway Trial MUST NOT be used for commercial production.**
- **Recommended Commercial Production Architecture:**
  - **Frontend / BFF:** Vercel **Pro** (`$20/seat/mo` commercial license + CDN edge headers).
  - **API & Persistent ARQ Workers:** **Google Cloud Run** (`min-instances >= 1` to eliminate cold starts, `2–4 GiB RAM`, auto-scaling + dedicated ARQ worker service/jobs) **or** **Railway Pro / dedicated ECS/container cluster** using [`infrastructure/railway/api.toml`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/infrastructure/railway/api.toml) & [`worker.toml`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/infrastructure/railway/worker.toml).
  - **Data Tier:** Dedicated Managed PostgreSQL 16 (PITR backups, `FORCE RLS`, `cloudpulse_app`), Dedicated TLS Redis (`noeviction`), and AWS S3 / Cloudflare R2 private buckets with lifecycle policies & SSE encryption.

---

## 4. Recommended Architecture & Data Flows

```text
Browser (HTTPS)
  │
  ├──(1) All UI + Authenticated / Demo API calls ──► Vercel Next.js App + BFF (/api/bff/[...path])
  │                                                    • HttpOnly, SameSite=Lax cookies (cp_access, cp_refresh)
  │                                                    • Double-Submit CSRF + Origin/Host check on mutations
  │                                                    • Strips raw JWTs before returning JSON to browser
  │                                                    │
  │                                          (HTTPS + Bearer JWT + X-Organization-Id + X-Forwarded-For)
  │                                                    ▼
  │                                          Containerized FastAPI Backend (Cloud Run Service / Railway)
  │                                            • Trusted proxy IP extraction (TRUSTED_PROXY_HOPS=1..2)
  │                                            • OpenAPI docs disabled in production
  │                                            • Fail-closed JWT JTI check ──► Managed / Upstash TLS Redis (rediss://)
  │                                            • Tenant validation ──► SELECT set_config(..., true)
  │                                                    │                    ▼
  │                                                    │         Neon / Managed PostgreSQL 16
  │                                                    │           • FORCE ROW LEVEL SECURITY (19 tables)
  │                                                    │           • cloudpulse_app (NOBYPASSRLS)
  │                                                    │           • Direct MIGRATION_DATABASE_URL for Alembic
  │                                                    │
  └──(2) Direct Billing File PUT ──────────────────────┴─► Private S3 / R2 Bucket (HTTPS Presigned URL, bypasses API body cap)
                                                              ▲
                                                              │ (3) Async Dispatch (JOB_RUNNER_MODE=arq | vercel_queue)
                                                              ▼
                                                   ARQ Worker / Cloud Run Job (--burst) / Vercel Subscriber
                                                     • BillingImportDispatchPayload validation
                                                     • execute_billing_import_job() ──► run_ingestion_job()
                                                     • Idempotent SHA-256 + atomic open-month replacement
```

---

## 5. Container Runtime & Cloud Run Readiness Inspection

Verified against [`backend/Dockerfile`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/Dockerfile) and [`infrastructure/cloudrun/`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/infrastructure/cloudrun/api-service.yaml):
- **Dynamic `$PORT` & Signals:** `CMD` invokes `exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --timeout-keep-alive 30 --timeout-graceful-shutdown 25`, ensuring PID 1 handles `SIGTERM` gracefully, binds Cloud Run's `8080` or Railway/Docker `8000`, and parses proxy scheme/headers cleanly.
- **Lean Production Builds:** Supports `--build-arg INSTALL_EXTRAS=none` to exclude `[dev]` tools (`pytest`, `mypy`, `ruff`, `bandit`, `pip-audit`) in deployment images while preserving `INSTALL_EXTRAS=dev` locally for `./scripts/verify_stack.sh`.
- **Health & Readiness Endpoints ([health/router.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/health/router.py)):**
  - `GET /health`: Process liveness probe (`startupProbe` / `livenessProbe`).
  - `GET /ready`: Dependency probe checking PostgreSQL `SELECT 1`, Redis `PING`, and Storage `check_ready()`, returning `503 degraded` when any mandatory dependency fails.
- **API & Worker Config Templates:** Reference Cloud Run manifests added in [`api-service.yaml`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/infrastructure/cloudrun/api-service.yaml) (`2Gi` RAM, `1` CPU, `concurrency=40`, `minScale=0`, `maxScale=1`, `timeout=300s`) and [`worker-job.yaml`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/infrastructure/cloudrun/worker-job.yaml) (`arq app.worker.main.WorkerSettings --burst`, `maxRetries=2`, `timeout=600s`).

---

## 6. Service Responsibilities & Environment Variable Matrix

Complete production template in [`.env.production.example`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/.env.production.example):

| Service | Env Variables | Secret Store Location | Notes |
| :--- | :--- | :--- | :--- |
| **Frontend & BFF (Vercel)** | `NEXT_PUBLIC_API_URL`, `BACKEND_INTERNAL_URL` | Vercel Project Env Vars | Zero DB, Redis, S3, or JWT secrets in frontend bundle; BFF proxies server-side via `BACKEND_INTERNAL_URL`. |
| **Backend API** | `ENVIRONMENT`, `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET_KEY`, `MASTER_KEK_B64`, `CORS_ORIGINS`, `TRUSTED_PROXY_HOPS`, `ENABLE_PUBLIC_DEMO`, `STORAGE_BACKEND`, S3/Blob keys, `JOB_RUNNER_MODE`, `RUN_MIGRATIONS_ON_STARTUP=false` | Cloud Run Secret Manager / Railway Secrets | `Settings` fails startup fast if any dev default, localhost URL, `local` storage, or wildcard `*` CORS origin is set. |
| **Worker / Job** | Same runtime secrets as API + `RUN_MIGRATIONS_ON_STARTUP=false` | Cloud Run Secret Manager / Railway Secrets | Uses `cloudpulse_app` (`NOBYPASSRLS`) and `worker_db_session()`. |
| **Pre-Deploy Migration Job** | `MIGRATION_DATABASE_URL`, `DATABASE_URL` | CI / Cloud Run Admin Job Only | Must use **direct non-pooled** Postgres endpoint (`-pooler` rejected at config validation). Never run concurrently from API replicas. |

---

## 7. Security Boundaries & Recruiter Demo Isolation

1. **Tenant Isolation:** Every organization query runs inside transaction-scoped `SET LOCAL` under `FORCE ROW LEVEL SECURITY` (`19` tables) using non-superuser `cloudpulse_app` (`NOBYPASSRLS`).
2. **BFF Auth & CSRF:** Browser receives only `HttpOnly`, `SameSite=Lax` cookies (`cp_access`, `cp_refresh`) and an unreadable double-submit CSRF cookie check; raw JWT/refresh tokens are redacted from JSON responses by [`route.ts`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/src/app/api/bff/%5B...path%5D/route.ts).
3. **Proxy IP & Rate Limiting:** `extract_client_ip()` resolves `valid_ips[-min(trusted_proxy_hops, len)]`, preventing attackers from bypassing IP limits via spoofed leftmost `X-Forwarded-For` entries.
4. **Fail-Closed Redis Revocation:** Every authenticated request — **including Explore Demo sessions** — executes `redis.get(revoked_jti:<jti>)`. Outages or Upstash quota exhaustion return **`HTTP 503 AUTH_REVOCATION_UNAVAILABLE`** cleanly without authorizing unverified tokens. Rate-limiters degrade non-fatally with sanitized structured logs.
5. **Explore Demo Guardrails:**
   - Gated behind `ENABLE_PUBLIC_DEMO=false` until production/staging verification passes (`test_stage10_release_readiness.py`).
   - Demo JWTs omit refresh tokens, carry `is_demo=True` (`30m` TTL), are locked to `demo_list_workspaces()` org IDs, get `viewer` permissions (`analytics:read`, `org:read`), are blocked `403` from all persistent mutations (`POST`/`PUT`/`PATCH`/`DELETE`), connections, uploads, audit logs, and real tenant orgs, and only permit strictly stateless `POST /api/v1/optimization/simulate` runs (`test_deployment_readiness.py`).

---

## 8. Gated Live-Verification Runbook *(Execute ONLY When Explicitly Authorized)*

> **Cost / Resource Legend:** **[CREATES RESOURCE]** provisions external cloud state; **[BILLABLE RISK]** can incur usage/overage charges if exceeded; **[READ-ONLY PROBE]** consumes free requests only.

1. **Prerequisites *(Manual)*:** Confirm target platform accounts (Vercel frontend project, GCP project with billing + Spend Cap `$0.50` / Railway workspace, Neon project, Upstash Redis database, private S3/R2 bucket or private Vercel Blob store).
2. **Service Provisioning **[CREATES RESOURCE] [BILLABLE RISK on GCP/S3 beyond free tier]*:**
   - Provision Neon Postgres DB (copy both `-pooler` `DATABASE_URL` and direct `MIGRATION_DATABASE_URL` with `?sslmode=require`).
   - Provision Upstash Redis (`rediss://...`, eviction `noeviction`).
   - Provision private S3/R2 bucket (`Block Public Access = ON`, CORS limited strictly to frontend HTTPS origin for `PUT`/`GET`).
   - Build slim backend container image (`docker build --build-arg INSTALL_EXTRAS=none -t ... ./backend`).
3. **Secret Placement:** Load runtime secrets from `.env.production.example` into backend/worker Secret Manager; keep `ENABLE_PUBLIC_DEMO=false`; set `NEXT_PUBLIC_API_URL` and `BACKEND_INTERNAL_URL` in Vercel Frontend Env Vars.
4. **Database Bootstrap & Migrations **[CREATES RESOURCE]*:** Run `python -m app.core.bootstrap_roles --phase pre`, `alembic upgrade head`, and `python -m app.core.bootstrap_roles --phase post` using `MIGRATION_DATABASE_URL`; verify `SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'cloudpulse_app'` returns `f, f` and `pg_class` shows `19` `FORCE RLS` tables.
5. **Private Storage Probe **[READ-ONLY PROBE]*:** Call `GET /ready` on backend API and assert `"storage": "ok"`; confirm unauthenticated HTTP `GET` to raw bucket/blob URL returns `403`/`404` (never public access).
6. **Redis TLS Probe **[READ-ONLY PROBE]*:** Confirm `GET /ready` returns `"redis": "ok"` over `rediss://`; test logout revokes `jti` (`401` on replay).
7. **Queue Publish & Execution Test:** Upload a synthetic FOCUS CSV via `/api/v1/ingestion/uploads/presign` -> direct S3 `PUT` -> `/uploads/complete` (`202` queued); dispatch worker (`arq --burst` or worker service / `vercel_subscriber`) and verify `status="completed"`, idempotent duplicate re-upload (`duplicate_skipped`), and exact `Decimal` reconciliation.
8. **End-to-End API + BFF Verification:** Register a test staging org via Vercel Frontend UI, complete onboarding + upload, verify Pulse Overview / Explorer / Forecasting / Optimization render real Postgres + DuckDB results, test `logout` cookie clearing and expired token redirect.
9. **Tenant Isolation Audit:** Create Tenant A & Tenant B via staging API; verify cross-tenant `X-Organization-Id` returns `403` and cross-tenant presign/completion keys return `400`/`403`.
10. **Recruiter Demo Cutover Gate *(Only after Steps 1–9 pass)*:** Seed demo workspaces (`python -m app.modules.demo.seeder`), flip `ENABLE_PUBLIC_DEMO=true`, re-test demo UI catalog, and verify `POST /api/v1/connections`, `POST /api/v1/budgets`, `GET /api/v1/audit-logs`, and non-demo org reads all return `403`.
11. **Backup & Restore Drill:** Run `SOURCE_DATABASE_URL="<direct MIGRATION_DATABASE_URL>" ./scripts/backup_and_restore.sh` into an isolated restore DB (never touching live DB) and confirm checksum + row/RLS counts match.
12. **Rollback & Cleanup:**
    - Frontend/API rollback: promote previous Vercel deployment / Cloud Run Revision (`100%` traffic shift in `< 10s`).
    - Migration rollback: never blindly downgrade live data; restore pre-migration `pg_dump` snapshot cleanly if schema regression occurs.
    - Teardown test orgs / temporary staging artifacts after verification.

---

## 9. Cost / Quota Risks & Unresolved Blockers

| Risk / Blocker | Details & Mitigation |
| :--- | :--- |
| **Railway Staging Trial Expiry** | `cloudpulse-staging` sits on an expiring 30-day Railway trial across 2 projects (`5` services). Permanent staging migration requires executing Priority 3 (`Neon` + `Upstash` + `S3/R2` or `Vercel Blob`) once authorized. |
| **GCP Cloud Run Egress & Billing Lag** | `1 GiB/mo` NA free egress + multi-minute Spend Cap delay requires `maxScale=1`, direct S3 uploads, rate limits, and a `$0.50` Pub/Sub billing safeguard. |
| **Vercel Hobby Beta & Non-Commercial Terms** | Standard `500 MB` Python bundle cap blocks `825.28 MiB` backend without `Large Functions` Beta; `vercel-blob` Python presign unsupported (`HTTP 501`); Hobby prohibits commercial SaaS. |
| **Live Cloud Unverified Until Authorized** | All Priority 1–4 behaviors are tested locally (`pytest`, Docker Compose, Postgres 16 RLS, MinIO, Redis, Playwright E2E, Gitleaks), **not against live external Neon/Upstash/Cloud Run/Vercel Blob instances**. |
