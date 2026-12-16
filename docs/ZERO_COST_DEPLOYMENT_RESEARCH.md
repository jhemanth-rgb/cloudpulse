# CLOUDPULSE — Zero-Cost Deployment Infrastructure Investigation

**Date:** 2026-12-15  
**Scope:** Infrastructure investigation & planning ONLY (no new accounts created, no servers provisioned, no code modified, no Git commits pushed).  
**Preserved Staging Assets:**
- Frontend: `https://cloudpulse-staging.vercel.app` (Vercel Hobby `$0/mo`, project `prj_RGTLpHALmgx5gLBEyUWA6iNxnqgv`)
- Repository: `https://github.com/jhemanth-rgb/cloudpulse` (commit `2b5e5c7d3af0313bd4d5b5f004d6b94717694bcb`)
- Railway Staging (`cloudpulse-staging` / `staging`): `Postgres` (`postgres-ssl:18`), `Redis` (`redis:8.2`), S3 bucket `cloudpulse-billing-staging` (`iad`)
- Unrelated project `virtuous-adaptation`: untouched

**Excluded by Policy:** Railway upgrades/Hobby plan, paid subscriptions/add-ons, Oracle Cloud (excluded per user instruction), unverified trial-only assumptions.

---

## 1. Executive Summary

CLOUDPULSE's backend is a data-intensive Python service (`1.73 GB` Docker image, `1.1 GB` installed dependencies including `polars`, `duckdb`, `pyarrow`, `statsforecast`, `pandas`, `sqlalchemy[asyncio]`, `fastapi`, and `arq`). Live measurements inside Docker containers show:
- **Combined idle RSS (`docker stats`):** `339.1 MiB` (API) + `126.4 MiB` (Worker) = **`465.5 MiB`**
- **Active process `VmRSS` (`/proc/<pid>/status` post-test):** `418,368 kB` (`408.6 MiB`) `uvicorn` + `310,904 kB` (`303.6 MiB`) `arq` = **`712.2 MiB`**

Because a `512 MiB` runtime cannot safely run combined API + worker workloads (or Polars/DuckDB ingestion without OOM), **strictly cardless free PaaS platforms (`Render`, `Koyeb`, `Back4App`, `Vercel Python`, `Hugging Face Spaces Docker`) fail to satisfy every CLOUDPULSE requirement at zero cost**.

**Key Conclusion:**
1. **No zero-cost, zero-card platform simultaneously gives `>= 1–2 GiB` RAM, persistent `ARQ` background workers, native Docker, zero accidental charge risk, and zero code changes.**
2. **Smallest Compromises Required for Genuine ₹0/$0 Subscription Cost:**
   - **Rank #1 (Best Technical Fit, Requires Card for Billing Verification + Kill Switch + ARQ Burst Job Adaptation):** **Google Cloud Run (API, `1–2 GiB` RAM)** + **Google Cloud Run Jobs (`arq --burst` on ingestion completion)** + Vercel Frontend + Railway Staging DB/S3 (with TLS-protected Redis/DB transport handling).
   - **Rank #2 (Equivalent Serverless Alternative, Same Compromises):** **Azure Container Apps Consumption Plan + Jobs**.
   - **Rank #3 (No Auto-Overage Billing / Split Sandbox or Cardless Fallback with Tighter Memory or Worker Limits):** **Northflank Developer Sandbox** (`$0/mo`, card verification, always-on `2` services + `2` jobs, constrained to `512 MiB` `nf-compute-20` unless paid) or **ClawCloud Run** (`$5/mo` GitHub-verified recurring credit, no card, small third-party SLA).

---

## 2. Provider-by-Provider Comparison

> Note: Oracle Cloud is intentionally excluded from recommendations per project financial/platform constraints.

| Provider | Tier Type | Free RAM | Free CPU | Max Image / Bundle | Docker | ARM64 / AMD64 | Persistent Worker | Sleep / Cold Start | Max Execution | Monthly Quota | Persistent Disk | Network / Egress | Custom Domain + HTTPS | Env / Secrets | Ext Postgres & Redis | Payment Card Required? | Billing / Overage Risk |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Google Cloud Run + Jobs** | **Permanent Always Free** (+ `$300`/90d new trial) | Up to `32 GiB` config (`1–2 GiB` inside free pool) | Fractional–8 vCPU | **No hard image cap** (streamed) | Yes | Both `amd64` & `arm64` | **No free 24/7 loop**; use **Cloud Run Jobs** | Scale-to-zero (~3–8s Python cold start) | 60m HTTP / 24h Jobs (use `<=15m` for free bounds) | `180k` vCPU-s, `360k` GiB-s, `2M` req (Services); `240k` vCPU-s, `450k` GiB-s (Jobs) | Ephemeral memory-backed tmpfs | **`1 GiB/mo` NA egress** (`~$0.12/GB` overage) | Yes, managed TLS | Env vars + Secret Manager | Public TCP / TLS | **Yes** (Billing Account) | **Auto-bills overages** unless Pub/Sub Billing Kill Switch added |
| **Azure Container Apps (Consumption)** | **Permanent Always Free Grant** | `1–4 GiB` per replica | `0.5–2` vCPU | Standard OCI | Yes | Primarily `amd64` | **No free 24/7 loop**; use ACA Jobs | Scale-to-zero (~3–10s) | HTTP 240s–30m | `180k` vCPU-s (`50h`), `360k` GiB-s (`100 GiB-h`), `2M` req | Ephemeral (`4–8 GB` Azure Files extra) | Standard Azure egress billed beyond small free cap | Yes, managed TLS | Secrets store | Public TCP / TLS | **Yes** | **Auto-bills overages** cleanly per usage |
| **Northflank (Developer Sandbox)** | **Permanent Free Sandbox** | `nf-compute-10` (`256 MiB`) / `nf-compute-20` (`512 MiB`) | `0.1–0.2` vCPU | Standard OCI | Yes | `amd64` (Cloud) | **Yes** (`2` services + `2` jobs) | **Always-on** (no sleep) | Unlimited | Up to `2` services, `2` jobs, `1` addon | Ephemeral in sandbox | Platform sandbox quota | Managed subdomain + TLS | Env / Secret groups | Public TCP / TLS | **Yes** (identity check) | **Zero accidental billing** inside sandbox caps |
| **Render (Free)** | **Permanent Free** (web only) | **`512 MiB`** | `< 1` shared vCPU | Standard OCI | Yes | `amd64` | **No** (Workers `$7/mo` min; Cron `$1/mo` min) | Sleeps `15m` (~`60s` wake) | Request-based | `750 hrs/mo` (`100 GB` bandwidth) | None (ephemeral) | `100 GB/mo`, suspends at cap | Yes, HTTPS | Env / Secret files | Public TCP / TLS | **No** | **None** (suspends instead of billing) |
| **Koyeb (Free)** | **Permanent Free** (1 instance) | **`512 MiB`** | `0.1` vCPU | Standard OCI | Yes | `amd64` | **Blocked** on Free tier | Sleeps `1h` (`1–5s` wake) | HTTP request | `1` Free service | `2 GB` ephemeral SSD | Included up to cap | No custom domain on Free | Env / Secrets | Public TCP / TLS | **Card / hold (`~$29`)** in most signups | Free instance hard-capped unless upgraded |
| **Fly.io** | **Trial Credit / PAYG** (`$1` no card, `$5/mo` with card) | Configurable | Shared `1x` | OCI | Yes | `amd64` | Consumes credit (`1–2 GB` `> $5/mo`) | Auto-stop/start supported | Continuous / HTTP | `$1` once (no card) / `$5/mo` (with card) | `$0.15/GB-mo` even stopped | `$0.02+/GB` egress | Yes | `fly secrets` | Public TCP / TLS | No (`$1`) / Yes (`$5`) | **Rolls directly into PAYG billing** |
| **Hugging Face Spaces** | Free hardware only (`cpu-basic`), **Docker requires PRO** | `16 GB` | `2` vCPU | N/A | Requires **PRO (`$9/mo`)** (`HTTP 402` otherwise) | `amd64` | Would run inside Space | Sleeps `48h` | Continuous until idle | Paid sub required for Docker | `50 GB` non-persistent | Shared | `hf.space` HTTPS | Secrets | Outbound HTTPS/TCP | Card for PRO | **$9/mo mandatory subscription** for Docker Spaces |
| **Vercel Serverless (Python)** | **Permanent Free (Hobby)** | Fixed `2 GB` | `1` vCPU | **`500 MB` Python bundle limit** (Large 5 GB beta / Perf Pro) | No | Serverless Lambda | **No** (no persistent workers) | Serverless (`<1s`–3s) | `300s` (Fluid Compute) | `1M` invocations, `100 GB` transfer | None | `100 GB` | Yes | Encrypted Env | TCP over TLS | **No** | Suspends at fair-use limits |
| **Cloudflare Workers / Containers** | Workers Free / **Containers Paid (`$5/mo` min)** | Workers **`128 MB`**; Containers paid (`>= $5/mo`) | `10ms` CPU (Free Workers) | No Docker on Free | Paid (`$5/mo` Workers Paid) | V8 Isolate (Free) | **No** on Free | Isolate | `10ms` CPU Free | `100k` req/day | No | Free Workers generous | Yes | Secrets | HTTP/Hyperdrive (limited) | Card for Containers (`$5/mo`) | Containers require **`$5/mo` subscription** |
| **Deno Deploy** | **Permanent Free** | `150 GiB-hrs/mo` | `10 hrs/mo` active | No Docker / No Python | **No** | V8 JS/TS/Wasm only | No | Scale-to-zero (`20–30s`) | Request-based | `1M` req, `20 GiB` egress | None | `20 GiB/mo` | Yes (5 domains) | Env vars | JS drivers only | **No** | Suspends at cap |
| **ClawCloud Run** | **Monthly Free Credit (`$5/mo`, GitHub `>=180d`)** | Up to `8 GB` ceiling (`1 GB / 0.5 vCPU` lasts ~1 mo) | Up to `4` vCPU ceiling | Standard OCI | Yes | `amd64` | Single container possible | Auto-pause/scale | Continuous within `$5` | `$5/mo` credit | `10 GiB` | Limited | Subdomain HTTPS | Env vars | Outbound TCP | **No** (GitHub login) | Small independent PaaS; reliability/SLA risk |
| **Back4App Containers** | **Permanent Free** | **`256 MiB`** | `0.25` vCPU | OCI | Yes | `amd64` | Shared container only | Idles on low traffic | HTTP | Monthly transfer cap | Ephemeral | `100 GB` | Yes | Env vars | Public TCP | **No** | Suspends at limits (`256 MiB < 466 MiB`) |
| **Railway (Separate Account)** | **Trial (`30d / $5`) then Free (`$5/mo`, `0.5 GB`, `3` svcs)** | `0.5 GB` post-trial | `1` vCPU | OCI | Yes | `amd64` | `arq` polling blocks idle sleep & drains `$5` | Sleeps `5–10m` idle | Continuous until `$5` spent | `$5/mo` non-rollover | `0.5 GB` | `$0.05/GB` egress | Yes | Built-in | Internal | No | **Prohibited by Railway AUP** (*"evading usage or billing limits"*) if bypassing existing account caps |

---

## 3. Permanent Free-Tier Eligibility Classification

- **Permanently Free (No Expiring Trial Needed):**
  - **Vercel Hobby** (Frontend — already live at `https://cloudpulse-staging.vercel.app`)
  - **Google Cloud Run / Cloud Run Jobs Always Free** (`180k` vCPU-s + `360k` GiB-s Services; `240k` vCPU-s + `450k` GiB-s Jobs)
  - **Azure Container Apps Consumption Free Grant** (`180k` vCPU-s + `360k` GiB-s + `2M` requests)
  - **Northflank Developer Sandbox** (`2` always-on services + `2` jobs + `1` addon within sandbox compute caps)
  - **Render Free Web Services** (`750` hrs/mo, `512 MiB`, no workers) & **Koyeb Free** (`1` instance, `512 MiB`, no workers)
  - **Upstash Redis Free** (`500k` commands/mo, `250 MB`, native TLS, no card)
- **Limited Monthly Credit (Pauses/Bills When Spent):**
  - **Railway Free** (`$5/mo`, `0.5 GB` RAM, `3` services max, idle sleep)
  - **ClawCloud Run** (`$5/mo` recurring credit tied to GitHub account `>= 180d`)
- **Temporary Trial / Expiring Promotional Credits (NOT Permanent Free):**
  - **Google Cloud `$300` / 90-day credit**, **AWS EC2 `t2/t3.micro` (12 months only)**, **Railway 30-day `$5` Trial**, **Fly.io `$1` one-time credit**
- **Paid-Only for Required Capability (Disqualified):**
  - **Hugging Face Docker Spaces** (`$9/mo` PRO required), **Cloudflare Containers** (`$5/mo` Workers Paid base required), **Render Background Workers** (`$7/mo` min), **Deno Deploy** (JS/TS only — incompatible with Python/Polars/DuckDB)

---

## 4. Financial Risks & Guardrails

1. **Google Cloud Run & Azure Container Apps Egress / Traffic Amplification:**
   - **Risk:** Cloud Run Always Free includes only **`1 GiB/mo`** North America internet egress (`~$0.12/GB` beyond). An open endpoint serving large exports or abusive traffic spikes (`2 GiB` container active continuously 24/7 = `2 × 2,628,000 = 5.25M GiB-sec` = **`~$12–$15/mo`**!) will charge the linked billing card automatically.
   - **Mitigation (Mandatory before use):**
     1. Set `max-instances = 1`, `concurrency = 40`, `min-instances = 0`, `ENABLE_PUBLIC_DEMO = false`, and strict FastAPI/BFF rate limits.
     2. Keep `Cloud Billing Budget` (`$0.50` / `$1.00` thresholds) connected via **Pub/Sub -> Cloud Run Function (`updateBillingInfo(billingAccountName='')`)** as an automated **hard Billing Kill Switch** so charges can never snowball.
     3. Keep large billing CSV/Parquet uploads **direct browser -> S3 presigned URL** (so file bytes never egress through Cloud Run).
2. **Railway Staging DB/Redis Public Egress (`$0.05/GB`):**
   - If an external compute host queries Railway Postgres/Redis over a public TCP proxy, outbound DB/Redis bytes deduct from Railway's `$5/mo` Free allowance. Using `arq --burst` (zero continuous polling) keeps Redis traffic near zero (`< 1,000` commands/mo).
3. **Separate Railway Account (Section 7 Analysis):**
   - **Status:** **NOT RECOMMENDED & NOT PERMITTED.** Railway's Acceptable Use Policy explicitly forbids *"evading usage or billing limits"*. Even if a separate individual owned an independent account, once its 30-day Trial ends, the permanent Free plan shrinks to **1 project, 3 services, `0.5 GB` RAM**, which still cannot safely host CLOUDPULSE (`408.6 MiB` API + `303.6 MiB` Worker) and causes an active ARQ worker to burn credits without sleeping.

---

## 5. Architecture & Technical Compatibility Validation (Verified from Repository)

Inspected actual repository manifests and containers directly:

- **Dependencies ([backend/pyproject.toml](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/pyproject.toml)):**
  - Runtime packages (`20`): `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `email-validator`, `sqlalchemy[asyncio]`, `asyncpg`, `alembic`, `redis`, `arq`, `argon2-cffi`, `pyjwt`, `cryptography`, `structlog`, `polars`, `duckdb`, `pyarrow`, `boto3`, `statsforecast`, `pandas`.
  - Current [backend/Dockerfile](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/Dockerfile) installs `".[dev]"` (`pytest`, `ruff`, `bandit`, `mypy`, `pip-audit`). Production builds can install `"."` only (`~150 MB` smaller on disk), though `site-packages` remains **`~950 MB–1.1 GB`** because of `polars`, `duckdb`, `pyarrow`, `pandas`, `numpy`, `scipy`, and `statsforecast` — exceeding Vercel Hobby's `500 MB` standard Python bundle limit.
- **ARM64 Compatibility (Verified Empirically):**
  - Executed inside `cloudpulse-backend` container: `aarch64 Linux-7.0.14-linuxkit-aarch64-with-glibc2.41` with `polars 1.44.2`, `duckdb 1.5.6`, `statsforecast 2.1.1`, `numpy 2.5.5`, `scipy 1.18.1` — **100% ARM64-compatible** and passes all `44` pytest suites (`verify_stack.sh`). Supports both `linux/amd64` (Cloud Run/Azure/Render/Northflank) and `linux/arm64` (Cloud Run ARM).
- **Startup Commands & Probes ([entrypoint.sh](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/entrypoint.sh), [health/router.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/health/router.py)):**
  - **API Start:** `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --timeout-keep-alive 30` (`--workers 1` saves ~250–350 MiB RAM vs `--workers 2` on 1–2 GiB free containers).
  - **Worker Start (Persistent):** `arq app.worker.main.WorkerSettings`
  - **Worker Start (Serverless Burst):** `arq app.worker.main.WorkerSettings --burst` (processes queued jobs in Redis and exits 0 cleanly, calling `on_shutdown` to dispose `AsyncEngine` and Redis client).
  - **Health / Readiness:** `GET /health` (liveness) and `GET /ready` (verifies Postgres `SELECT 1`, Redis `PING`, and S3 bucket `head_bucket`; returns `200` or `503`).
- **Required Environment Variables ([config.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/config.py)):**
  - Core: `ENVIRONMENT=staging`, `DATABASE_URL` (`postgresql+asyncpg://cloudpulse_app:...`), `MIGRATION_DATABASE_URL` (`postgresql+asyncpg://postgres:...`), `REDIS_URL`, `RUN_MIGRATIONS_ON_STARTUP` (`true` on API migration or pre-deploy job, `false` on worker)
  - Security: `JWT_SECRET_KEY` (`>=32` chars), `MASTER_KEK_B64` (32-byte base64), `ENABLE_PUBLIC_DEMO=false`, `CORS_ORIGINS='["https://cloudpulse-staging.vercel.app"]'`
  - S3 / Railway Bucket: `STORAGE_BACKEND=s3`, `S3_ENDPOINT_URL`, `S3_PUBLIC_ENDPOINT_URL`, `S3_ADDRESSING_STYLE=virtual`, `S3_REGION=auto`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`
  - Rate/Upload Bounds: `AUTH_RATE_LIMIT_PER_MINUTE=10`, `PRESIGN_RATE_LIMIT_PER_HOUR=20`, `ANALYTICS_RATE_LIMIT_PER_MINUTE=120`, `DEMO_SESSION_RATE_LIMIT_PER_MINUTE=30`, `MAX_UPLOAD_BYTES=104857600`, `INGESTION_TIMEOUT_SECONDS=180`
- **Splitting API vs Analytics/Worker Safely:**
  - Cannot split out `Polars`/`DuckDB`/`StatsForecast` from API without moving analytics/forecasting/PVM/simulation routers into a second microservice (major rewrite violating *"Avoids unnecessary application rewrites"*). Keeping a single `backend/Dockerfile` (`prod` extra excluded from dev deps) powering both the HTTP API service and the `--burst` worker job preserves 100% of modules with zero rewrite.

---

## 6. Recommended Deployment Topology (Ranked Top 3)

### Rank #1 (Recommended Technical Solution): Split Google Cloud Run (API) + Cloud Run Jobs (`arq --burst` Worker) + Vercel Frontend + Railway Staging Data
```text
Browser ──HTTPS──▶ Vercel Staging (https://cloudpulse-staging.vercel.app)
                     │  (HttpOnly Cookie + CSRF BFF -> BACKEND_INTERNAL_URL)
                     ▼
        Google Cloud Run Service (us-central1, 2 GiB RAM / 1 vCPU, min=0)
           │ FastAPI + Polars + DuckDB + StatsForecast + PVM + Optimization
           ├── Enqueues ARQ job ──▶ Redis (TLS) & Triggers Cloud Run Job
           │                              │
           │                              ▼
           │                  Google Cloud Run Job (`arq ... --burst`, 2 GiB RAM)
           ▼                              │
   Railway Staging Postgres ◀─────────────┘ (over TLS: postgresql+asyncpg)
   Railway Staging S3 Bucket (direct presigned browser PUT/GET over HTTPS)
```
- **Expected Monthly Subscription Cost:** `$0 / ₹0` within Always Free bounds (`180k` vCPU-s, `360k` GiB-s Services + `240k` vCPU-s, `450k` GiB-s Jobs, `1 GiB` NA egress).
- **Card Required?** **Yes** (GCP billing verification).
- **Sleeps / Cold Start?** **Yes** (scale-to-zero; ~3–8s cold start on `1.7 GB` Python image).
- **Background Workers Available?** **Yes, via Cloud Run Jobs (`arq --burst`)** triggered cleanly after `/api/v1/ingestion/complete` (replaces continuous 0.5s polling while keeping ARQ, Redis state, retries, and `worker_db_session` RLS intact).
- **Main Limitations:** (1) Requires payment card + automated Pub/Sub Billing Kill Switch; (2) Railway Redis public TCP proxy lacks TLS (see §10 — strongly consider Upstash Free `rediss://` for Redis OR `stunnel`/TLS wrapper if strict transport encryption is required across clouds); (3) Needs small trigger adapter in `ingestion/service.py` (~30 lines) to launch the Cloud Run Job execution when `JOB_RUNNER_MODE=cloud_run_job`.
- **What Could Cause Charges:** Exceeding `1 GiB/mo` internet egress (`$0.12/GB`), `> 50` active API hours/mo at `2 GiB`, or forgetting the Billing Kill Switch during traffic abuse.

### Rank #2: Split Azure Container Apps Consumption Plan (API) + ACA Job (`arq --burst`)
- **Expected Monthly Subscription Cost:** `$0 / ₹0` inside monthly grant (`180k` vCPU-s, `360k` GiB-s, `2M` requests).
- **Card Required?** **Yes** (Azure subscription).
- **Sleeps?** **Yes** (`minReplicas: 0`).
- **Background Workers Available?** **Yes, via ACA Event/Manual Jobs (`arq --burst`)**.
- **Main Limitations:** Higher cold-start/provisioning complexity; no dead-simple 1-function billing detach kill switch like GCP Pub/Sub; card billed automatically for overages.

### Rank #3: Northflank Developer Sandbox (Split `512 MiB` API + `512 MiB` Persistent ARQ Worker) — *No Auto-Overage Billing*
- **Expected Monthly Subscription Cost:** `$0 / ₹0` permanently.
- **Card Required?** **Yes** (identity verification; never charges within sandbox limits).
- **Sleeps?** **No** (always-on `2` services + `2` jobs).
- **Background Workers Available?** **Yes — true persistent `arq` worker** in its own container!
- **Main Limitations:** **Strict `512 MiB` (`nf-compute-20`) RAM ceiling per container** (`408.6 MiB` observed `uvicorn` RSS leaves `< 104 MiB` before Polars ingestion/AutoETS, making heavy CSV/Parquet uploads prone to OOM). Strictly useful only for small staging fixtures unless memory is tuned aggressively (`gc.collect()`, `--workers 1`, streaming Polars batches).

*(Strictly Cardless Note: If **no card of any kind** can be attached anywhere, **Render Free** + **Upstash Redis** fails `>= 1 GiB` RAM [`512 MiB`] and has zero free workers; **ClawCloud Run** [`$5/mo` GitHub credit] introduces third-party platform/credit-exhaustion risk. Thus **no strictly cardless provider meets every CLOUDPULSE requirement without compromise**.)*

---

## 7–11. Component Connectivity & Deployment Strategies

- **§7 API Deployment Strategy:** Build multi-stage `backend/Dockerfile` (`pip install --no-deps .` excluding dev test/lint tools to trim image layers), deploy on Cloud Run (`--memory 2Gi --cpu 1 --min-instances 0 --max-instances 1 --concurrency 40 --port 8000`) with `/ready` startup probe and `--workers 1`.
- **§8 Worker Deployment Strategy (Preserving ARQ Correctness):** Preserve `arq` job definitions in [backend/app/worker/main.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/worker/main.py) (`process_billing_import`, `worker_db_session`, RLS isolation). Run `arq app.worker.main.WorkerSettings --burst` inside a **Cloud Run Job** invoked asynchronously when `/api/v1/ingestion/complete` commits the queued job (`2` small changes needed only after approval: `--burst` flag/runner + Cloud Run Jobs API dispatch). Zero idle polling = `0` Redis polling drain and `0` idle compute cost.
- **§9 Database Connectivity (Railway Staging Postgres):**
  - Enable Railway TCP Proxy on `Postgres` (`postgres-ssl:18`).
  - Connect via `postgresql+asyncpg://<user>:<pw>@<proxy-host>:<proxy-port>/railway?ssl=require` (keep `db_pool_size=3`, `db_max_overflow=2` for serverless scale-to-zero safety!).
  - Preserve `bootstrap_roles.py` so `cloudpulse_app` (`NOSUPERUSER`, `NOBYPASSRLS`) owns runtime queries and `FORCE ROW LEVEL SECURITY` stays enforced.
- **§10 Redis Connectivity (Critical Transport Finding):**
  - `list-variables` on Railway `Redis` (`redis:8.2`) shows `REDISUSER`/`REDISPASSWORD`/`REDISHOST`/`REDISPORT` (`6379`) with **no TLS configuration** on its public TCP proxy. Exposing plaintext `redis://` across the public internet between Cloud Run and Railway exposes Redis `AUTH` + job payloads in transit.
  - **Safe Options:** (a) Use **Upstash Redis Free Tier (`rediss://...`, native TLS, 500k commands/mo, 250 MB, $0, no card)** specifically for cross-cloud TLS rate-limiting & ARQ metadata while keeping Railway `Postgres` + `S3` intact (since `arq --burst` uses `< 1,000` commands/mo!), OR (b) wrap Railway Redis inside an encrypted `stunnel`/TLS proxy if Railway Redis itself must remain the live cross-cloud endpoint.
- **§11 Object Storage (Railway Bucket):**
  - Set `S3_ENDPOINT_URL=https://t3.storageapi.dev`, `S3_PUBLIC_ENDPOINT_URL=https://t3.storageapi.dev`, `S3_ADDRESSING_STYLE=virtual`, `S3_REGION=auto`, `S3_BUCKET=cloudpulse-billing-staging`.
  - Apply bucket CORS allowing `https://cloudpulse-staging.vercel.app` (`PUT`, `GET`, `HEAD`, `OPTIONS`) so browser uploads stream directly to Railway S3 without touching Cloud Run bandwidth/egress!

---

## 12. Security Considerations

- **No Browser Token Exposure:** Keep Next.js same-origin BFF (`/api/bff/[...path]`) issuing `HttpOnly; Secure; SameSite=Lax` cookies (`cp_access`, `cp_refresh`) + `cp_csrf` double-submit header; store `BACKEND_INTERNAL_URL` ONLY in Vercel server-side environment variables (`NEXT_PUBLIC_API_URL` unset or non-secret API origin).
- **Fail-Closed BFF:** Ensure BFF upstream connection errors return clean `503 Service Unavailable` JSON without stack traces or internal URLs.
- **Strict Tenant Isolation:** Runtime continues using least-privilege `cloudpulse_app` (`NOBYPASSRLS`) with transaction-scoped `SET LOCAL app.current_tenant_id`, Argon2id password hashing, HS256 JWT + refresh rotation/reuse detection, and `ENABLE_PUBLIC_DEMO=false` until staging verification passes.
- **Secret Handling:** Pass DB/Redis/S3/JWT/KEK secrets exclusively via Cloud Run Secret Manager / provider secret stores (never in GitHub or Docker layers).

---

## 13. Proposed Implementation Steps (Await Approval Before Executing)

1. Configure Railway staging Postgres TCP Proxy + Bucket CORS (`https://cloudpulse-staging.vercel.app`), and decide Redis TLS path (Upstash Free `rediss://` vs TLS-tunneled Railway Redis).
2. Add optional `JOB_RUNNER_MODE` (`arq_poll` default for local/Docker vs `cloud_run_job` burst dispatch via `arq ... --burst`) behind clean config without altering existing local Docker Compose behavior.
3. Build & push `backend/` (`--platform linux/amd64` without `[dev]` bloat) to GCP Artifact Registry (`us-central1` — stays under `0.5 GB` Artifact Registry Always Free storage if cleaned to 1 image, or build single trimmed multi-stage image!).
4. Provision Cloud Run Service (`cloudpulse-api`, `2 GiB`, `min=0`, `max=1`) + Cloud Run Job (`cloudpulse-worker`, `2 GiB`) + Pub/Sub Billing Kill Switch (`$0.50` / `$1.00` cap).
5. Run `bootstrap_roles` + `alembic upgrade head` against Railway Postgres; verify `cloudpulse_app` `NOBYPASSRLS` + `19` `FORCE RLS` tables.
6. Set `BACKEND_INTERNAL_URL` on Vercel `cloudpulse-staging`, redeploy, and execute full live staging API + Playwright E2E + budget kill-switch verification.

---

## 14. Rollback Strategy

- **Frontend:** Instant 1-click rollback in Vercel to prior deployment `dpl_J6QE4gYF1KtfRV8C63ckEYXZChZs`, or unset `BACKEND_INTERNAL_URL` so BFF fails closed.
- **Backend / Worker:** Zero-cost delete of Cloud Run Service & Cloud Run Job (`gcloud run services delete` / `gcloud run jobs delete`) and disable public TCP Proxy on Railway Postgres/Redis — instantly restoring 100% private isolation with zero data loss (`cloudpulse-staging` Postgres & S3 bucket untouched).
- **Database:** Every Alembic migration (`0001`–`0007`) remains strictly additive/non-destructive; full `pg_dump` snapshot taken before running remote migrations.

---

## 15. Final Recommendation

| Option | Architecture | Monthly Cost | Card Required | Sleeps | Worker Available | Key Compromise / Risk |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **#1 (Recommended)** | **Google Cloud Run (`2 GiB`) + Cloud Run Jobs (`arq --burst`) + Vercel + Railway DB/S3 (+ Upstash TLS Redis)** | **₹0 / `$0`** (Always Free) | **Yes** (GCP Billing) | Yes (3–8s cold start) | Yes (`--burst` job trigger) | Card required + needs Pub/Sub Billing Kill Switch; `1 GiB` NA egress limit; minor burst trigger code (~30 LOC) |
| **#2** | **Azure Container Apps (`1–2 GiB`) + ACA Jobs (`arq --burst`) + Vercel + Railway DB/S3** | **₹0 / `$0`** (Free Grant) | **Yes** (Azure) | Yes | Yes (`--burst` job trigger) | Card required + auto-bills overage; less straightforward hard billing stop |
| **#3** | **Northflank Developer Sandbox (Split `512 MiB` API + `512 MiB` Worker) + Vercel + Railway DB/S3** | **₹0 / `$0`** (Sandbox) | **Yes** (Verification) | **No** (Always-on) | **Yes (Persistent loop)** | `512 MiB` RAM cap per container causes OOM risk on Polars/StatsForecast heavy jobs |

**Verdict:** Recommend **Option #1 (Google Cloud Run + Cloud Run Jobs with Pub/Sub Billing Kill Switch)** as the only reliable, high-RAM (`2 GiB`), `₹0/mo` architecture that preserves CLOUDPULSE's full feature set (Polars, DuckDB, StatsForecast, ARQ ingestion, RLS, cookie BFF) without paying for Railway Hobby. Awaiting your explicit confirmation on **(a)** Option #1 vs #2 vs #3 and **(b)** Railway Redis TLS handling (`Upstash Free rediss://` for cross-cloud queue/rate-limit vs keeping Railway Redis private/tunneled) before touching any cloud resources.
