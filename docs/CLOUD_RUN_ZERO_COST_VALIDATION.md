# CLOUDPULSE — Google Cloud Run Zero-Cost Validation & Risk Analysis

**Date:** 2026-12-15  
**Scope:** Financial, technical, and security validation ONLY (zero code changes, zero Git commits, zero GCP/Railway provisioning).  
**Target Architecture Under Review:**
- **Frontend:** Existing Vercel Staging (`https://cloudpulse-staging.vercel.app`, Hobby `$0/mo`)
- **Backend API:** Google Cloud Run Service (`us-central1` Tier-1, `2 GiB RAM` / `1 vCPU`, request-based billing, `min-instances=0`)
- **Background Worker:** Google Cloud Run Job (`arq app.worker.main.WorkerSettings --burst`, `2 GiB RAM` / `1 vCPU`)
- **Database & Object Storage:** Preserved Railway staging `Postgres` (`postgres-ssl:18`) and S3 bucket `cloudpulse-billing-staging` (`iad`)
- **Cache, Rate-Limiting & Queue:** Upstash Redis Free (`rediss://` TLS) evaluated vs Railway staging `Redis` (`redis:8.2`)

---

## Final Verdict

**`CONDITIONALLY FREE WITH BILLING RISK`**

Google Cloud Run Services + Cloud Run Jobs comfortably cover realistic recruiter-demo and staging workloads at **`$0.00/mo`** (`~1.3%` of monthly Always Free compute quotas and `<10%` of free egress under 100 demo sessions/month). **However, a mathematically hard `$0.00` bill ceiling cannot be strictly guaranteed across all GCP services**: Google Cloud Billing requires a payment method, Spend Cap enforcement has a **multi-minute telemetry delay** during which traffic spikes still incur billable usage, and auxiliary storage (`Artifact Registry` `0.5 GiB` limit vs our `380 MB` compressed image, plus `1 GiB/mo` NA internet egress cap) can generate small overages if misconfigured or abused.

---

## 1. Monthly Cloud Run API Usage at 2 GiB RAM / 1 vCPU

Using official Tier-1 region (`us-central1`) **Request-based billing** constants:
- **Free Tier (monthly, per billing account):** `180,000 vCPU-seconds`, `360,000 GiB-seconds`, `2,000,000 requests`.
- **Overage Rates (beyond free tier):** `$0.000024 / vCPU-second`, `$0.0000025 / GiB-second`, `$0.40 / 1M requests`.

### Resource Ceiling Math (`2 GiB RAM` + `1 vCPU`)
- Every `1` second of active instance execution (while at least one HTTP request is active, plus cold-start initialization and shutdown) consumes:
  - `1 vCPU-second`
  - `2 GiB-seconds`
- **Maximum free active hours per month:**
  - CPU cap: `180,000 vCPU-s ÷ 1 vCPU = 180,000 seconds = 50.0 hours/month`
  - Memory cap: `360,000 GiB-s ÷ 2 GiB = 180,000 seconds = 50.0 hours/month`
- **Idle-Time Behavior:** Under **Request-based billing**, Cloud Run bills `0 vCPU-s` and `0 GiB-s` while a warm instance sits idle waiting for its next HTTP request prior to scaling to zero (unlike Instance-based billing, which charges 100% of container lifetime).
- **Startup CPU Boost Effect:** Enabling Startup CPU Boost temporarily doubles `1 vCPU → 2 vCPU` during container boot plus a `10s` tail. For `80` cold starts/month (~`5s` boot + `10s` tail = `15s` boosted window), Startup CPU Boost adds `+1,200 vCPU-seconds` (`+0.67%` of the monthly CPU allowance) — negligible financially while shaving cold-start latency.

---

## 2. Independent Cloud Run Jobs Cost Calculation

Using official Tier-1 region **Cloud Run Jobs** pricing constants:
- **Free Tier (monthly, separate from Request-based Services):** `240,000 vCPU-seconds`, `450,000 GiB-seconds`.
- **Overage Rates (beyond free tier):** `$0.000018 / vCPU-second`, `$0.000002 / GiB-second`.

### Resource Ceiling Math (`2 GiB RAM` + `1 vCPU`)
- Every `1` second of job execution consumes `1 vCPU-s` and `2 GiB-s`.
- **Memory is the tighter limit:**
  - Memory cap: `450,000 GiB-s ÷ 2 GiB = 225,000 seconds = 62.5 execution hours/month`
  - CPU cap: `240,000 vCPU-s ÷ 1 vCPU = 240,000 seconds = 66.7 execution hours/month`
- **Realistic Cost per Ingestion Job (~20s active runtime including 4s container start):**
  - Consumes `20 vCPU-s` and `40 GiB-s`.
  - Free tier covers **`11,250` ingestion jobs/month** (`450,000 ÷ 40`) before `$0.01` is billed.
  - Overage cost if free tier were completely exhausted: `(20 × $0.000018) + (40 × $0.000002) = $0.00044` per 20-second job (`~$0.022` per 50 jobs).

---

## 3. Sufficiency for Recruiter-Demo & Ingestion Workloads

| Workload Dimension | Measured Requirement / Scenario | Monthly Always Free Cap | Verdict |
| :--- | :--- | :--- | :--- |
| **API Memory (`2 GiB`)** | Measured `uvicorn` `VmRSS`: `408.6 MiB` (`--workers 1` leaves ~`1.6 GiB` headroom for Polars/DuckDB/StatsForecast) | `2 GiB` selectable inside `180k`/`360k` free pool | **Sufficient** |
| **Worker Memory (`2 GiB`)** | Measured `arq` `VmRSS`: `303.6 MiB` (leaves ~`1.7 GiB` headroom for 50k–100k row CSV/Parquet ingestion) | `2 GiB` selectable inside `240k`/`450k` Job pool | **Sufficient** |
| **Compute Time** | `100` demo sessions (`~2,280s` API + `1,000s` ingestion) | `180,000s` Service / `225,000s` Job | **Sufficient (`< 2%` used)** |
| **Outbound Egress** | JSON responses via Vercel BFF (~`100 MB` at 100 sessions; **`~1.0 GB` at 1,000 sessions or heavy `/analytics/export.csv`**) | `1 GiB/mo` NA Premium Tier | **Tight at scale** (files must stay direct-S3) |
| **Container Registry (`380 MB`)** | Current `cloudpulse-backend:latest` compressed size is **`380 MB`** (`0.354 GiB`) | `0.5 GiB` Artifact Registry (or `ghcr.io` public) | **Exact risk if >1 tag stored in AR** |

---

## 4. Google Cloud Budgets, Spend Caps, Enforcement Delay & Limitations

Do **not** confuse standard Google Cloud Budgets with hard spend caps:

1. **Ordinary Google Cloud Budgets (`Alerts-Only`):**
   - Strictly observational notifications (email + Pub/Sub). They **never stop traffic or pause resources**.
   - Standard cost-table evaluation experiences **multi-hour latency (up to 24+ hours)** before invoice pipelines reflect true usage.
2. **Google Cloud Spend Caps (Supported on Cloud Run & Cloud Functions):**
   - Uses faster near-real-time estimated usage signals to pause Cloud Run services/jobs once a configured threshold hits 100% (coverage includes Cloud Run + Direct VPC Egress, NOT Compute Engine VPC connectors or external services).
   - **Critical Limitation (Official GCP Docs):** Spend caps are **explicitly NOT instantaneous hard caps**. Enforcement experiences a **multi-minute lag**, and **any traffic or compute overages incurred during that lag window are billed normally**. Best practice requires setting thresholds conservatively (e.g., `$0.10`–`$0.50`) and combining with `max-instances = 1`.
3. **Programmatic Pub/Sub Kill Switch (`updateBillingInfo(billingAccountName='')`):**
   - Detaching the billing account stops all billable GCP services project-wide once triggered, **but** still inherits Pub/Sub budget pipeline latency (cannot react faster than billing telemetry updates — up to hours if tied to standard budget alerts!).

---

## 5. Audit of Potentially Billable Supporting GCP Services

| Service | Free Tier Allowance | Exact Trigger / Rate Beyond Free Tier | Risk to CLOUDPULSE Staging & Mitigation |
| :--- | :--- | :--- | :--- |
| **Artifact Registry** | **`0.5 GiB-month`** per billing account | **`$0.10 / GiB-month`** (`~$0.000137 / GiB-hr`); same-region pull to Cloud Run is free | **HIGH probability of micro-charge (`$0.03–$0.08/mo`)** if 2+ versions of our `380 MB` image coexist (~`760 MB > 0.5 GiB`). Mitigate by pulling a public `ghcr.io` image OR building prod-only without `[dev]` + deleting old AR tag before pushing new tag. |
| **Cloud Build** | **`2,500` build-min/mo** (`e2-standard-2` default pool) | Exceeding `2,500 min` (`$0.003/min`) or using high-CPU machine pools | **Zero cost** if building in GitHub Actions and pushing only the built image (recommended: `0` Cloud Build mins, `0` Cloud Build GCS bucket usage). |
| **Google Cloud Storage (GCS)** | **`5 GB-months`** Standard in US Free regions (`us-central1`), `5,000` Class A / `50k` Class B ops | Exceeding `5 GB` or multi-region bucket (`US` multi-region is NOT Always Free!) | Keep all billing storage on Railway `cloudpulse-billing-staging`; if Cloud Build is avoided via GitHub Actions, GCS usage = **`0 bytes`**. |
| **Cloud Logging** | **`50 GiB / project / month`** | `$0.50 / GiB` ingested beyond `50 GiB` | Low risk under demo rate limits; avoid `DEBUG` SQL echo logging (`LOG_LEVEL=INFO`). |
| **Cloud Pub/Sub** | **`10 GiB / month`** | `$40 / TiB` beyond `10 GiB` | Minimal (`< 1 MB/mo` if used strictly for budget notifications). |
| **Eventarc** | **`50,000` events / month** (`$0` Google/PubSub sources) | Beyond `50k` events (`$0.20/10k` custom) | **Not needed** if Cloud Run Service calls `jobs.run` directly via Cloud Run Admin API v2. |
| **Cloud Scheduler** | **`3` jobs / month** per billing account | `$0.10 / job / mo` above `3` jobs | Use **1** job (within free `3`) for orphaned Postgres job recovery sweep. |
| **Networking / Egress** | **`1 GiB / mo`** NA Premium internet egress (`0` extra VM cost with Direct VPC Egress / default route) | **`$0.12 / GiB`** above `1 GiB/mo`; Serverless VPC Access VMs bill 24/7 (`~$15+/mo`) | **NEVER create a Serverless VPC Access connector.** Use default outbound routing (`$0` idle infra) and direct S3 presigned URLs so file transfers bypass Cloud Run egress. |

---

## 6. Can a Hard `$0.00` Maximum Bill Be Technically Enforced?

**No — not with mathematical certainty across all GCP services.**  
Reasons verified from Google Cloud documentation:
1. A billing account with a valid payment card is mandatory to deploy Cloud Run.
2. Both Cloud Run Spend Caps (**minutes of lag**) and Pub/Sub budget kill switches (**up to hours of billing lag**) allow unblocked consumption during sudden burst/egress spikes before enforcement executes.
3. Auxiliary services outside Cloud Run compute (`Artifact Registry > 0.5 GiB` even transiently for a few hours, cross-region pulls, or egress `> 1 GiB/mo`) generate fractional-dollar bills cleanly unless avoided by architecture (`ghcr.io` image + direct S3 + strict `max-instances=1` + Cloud Run Spend Cap + rate limiting).

---

## 7. Secure Connectivity to Preserved Railway PostgreSQL & S3 Bucket

- **Network Path Without Paid GCP Networking:** Cloud Run Services and Cloud Run Jobs reach public internet endpoints directly via Cloud Run's default outbound routing (`$0` extra infrastructure cost — unlike Serverless VPC Access VMs).
- **Railway Staging PostgreSQL (`postgres-ssl:18`):**
  - Enabling Railway's TCP Proxy exposes `<host>:<port>` externally.
  - Because Railway's `postgres` template bundles `postgres-ssl:18` (TLS enabled), Cloud Run connects over encrypted TLS using `postgresql+asyncpg://cloudpulse_app:<pw>@<host>:<port>/railway?ssl=require` with reduced pool settings (`db_pool_size=3`, `db_max_overflow=2`) so `min-instances=0` scale events do not exhaust connection limits.
  - Note: Railway charges egress (`$0.05/GB`) against Railway's `$5/mo` Free allowance for public DB queries — small JSON responses stay minimal (`< 100 MB/mo` -> `$0.005` internal allowance).
- **Railway Staging Object Storage (`cloudpulse-billing-staging`):**
  - Uses HTTPS directly (`https://t3.storageapi.dev`, `S3_ADDRESSING_STYLE=virtual`, `S3_REGION=auto`) — encrypted end-to-end with zero paid proxy.
  - Presigned PUT/GET URLs direct browser upload traffic directly to Railway S3 (bypassing Cloud Run ingress/egress entirely).

---

## 8. Upstash Redis Free vs Railway Redis Evaluation

### Critical Railway Redis Security Gap
- Inspected `cloudpulse-staging` `Redis` variables (`list-variables`): Railway `redis:8.2` template exposes unencrypted `REDISPORT=6379` over Railway TCP Proxy with **no TLS termination**. Sending `REDIS_PASSWORD`, JWT revocation tokens, and ARQ job data across the public internet in plaintext fails transport-security standards.

### Upstash Redis Free Tier (`$0/mo`, No Credit Card, Native `rediss://` TLS)
- **Limits:** `500,000` commands/month, `250 MB` storage, `10 GB/mo` bandwidth, `10 MB` max request, `1 database/account`.
- **Actual Command Audit in CLOUDPULSE Codebase:**
  - Every authenticated request: `1` `GET` for JWT revocation check ([dependencies/auth.py:57](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/dependencies/auth.py#L57)).
  - Rate-limited auth/demo/presign/sim endpoints: `1` Lua `EVAL` (`INCR` + `EXPIRE`) ([core/rate_limit.py:45](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/rate_limit.py#L45)).
  - Logout: `1` `SETEX` ([auth/service.py:243](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/auth/service.py#L243)).
  - Enqueue + ARQ `--burst` + cache invalidation (`KEYS cp:v1:org:...` + `DELETE` in [ingestion/pipeline.py:475](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/pipeline.py#L475)): ~`18–25` commands per upload job.
  - Client keepalive (`core/redis.py:20`): `health_check_interval=30` only pings while instance is actively holding a connection.
- **Why `--burst` Makes Upstash Viable:** A persistent ARQ worker (`poll_delay=0.5s`) emits ~`5.18M` commands/month (`10×` over Upstash Free). Switching to **Cloud Run Jobs (`arq --burst`)** removes 100% of idle polling, cutting total Redis traffic for 100 demo sessions + 50 uploads to **~`7,000` commands/month (`1.4%` of Upstash Free's `500,000` cap)** with **end-to-end TLS (`rediss://`)** and zero card requirement. *(Note: Preserved Railway `Redis` remains intact and untouched inside `cloudpulse-staging`.)*

---

## 9. Durable Worker Dispatch Mechanism (Retries, Idempotency & Crash Recovery)

To eliminate idle polling while preserving 100% job durability, ARQ retries, and row-level idempotency:

1. **PostgreSQL Durable Outbox State (Already Built):** `/api/v1/ingestion/complete` atomically commits `BillingImportJob(status="queued")` inside PostgreSQL before queuing Redis.
2. **Immediate Asynchronous Cloud Run Job Trigger:** After `arq_pool.enqueue_job(...)`, Cloud Run Service issues an asynchronous `projects.locations.jobs.run` call via Cloud Run Admin API v2 (`roles/run.invoker` IAM, ~`100 ms` non-blocking trigger) and immediately returns `202 / 201 queued` to the browser.
3. **Burst Worker Execution + ARQ Retries (`Worker.main(burst=True)` Verified):**
   - Inspected `arq.worker.Worker.main` and `_poll_iteration`: when started with `--burst`, ARQ polls `zrangebyscore` for pending jobs (`arq:queue`), processes them concurrently up to `max_jobs`, and checks `zcard(arq:queue)`.
   - If a transient S3/DB error triggers ARQ retry (`max_tries=3` with backoff), the deferred job remains in `arq:queue` (`zcard > 0`), so the burst container **remains alive cleanly through deferred retries** until `zcard == 0`, then closes connections in `on_shutdown` and exits `0`.
   - Permanent `UploadValidationError` failures mark `status="failed"` immediately without retrying.
4. **Crash Recovery via Cloud Scheduler Watchdog (1 of 3 Free Jobs):**
   - If a Cloud Run Job is `SIGKILL`ed mid-flight or `jobs.run` fails transiently, `BillingImportJob` stays in `queued` or stale `processing`.
   - A lightweight Cloud Scheduler sweep (every `30 min`, inside the `3` free jobs/billing account) triggers a recovery endpoint/job that finds `status='queued'` or `processing` older than `10 min`, re-enqueues the job ID to ARQ, and runs `--burst`.
   - Existing SHA-256 file checks, deterministic `idempotency_hash` keys, and open-month atomic replacement in `pipeline.py` guarantee **zero double-counted billing rows**.

---

## 10. Monthly Workload Simulation (Small Recruiter Demo)

**Simulated Baseline (`100` recruiter/reviewer sessions + `50` synthetic/staging billing uploads + `1` scheduler sweep every 30 min):**

| Metric | Monthly Simulated Consumption | Free Tier Allowance | % Used | Estimated Charge |
| :--- | :--- | :--- | :--- | :--- |
| **Cloud Run Service Compute (`2 GiB / 1 vCPU`)** | `2,280 s` (`1,800s` active reqs + `480s` cold starts) + `1,200` CPU-boost vCPU-s = **`3,480 vCPU-s` / `4,560 GiB-s`** | `180,000` vCPU-s / `360,000` GiB-s | `1.9%` / `1.3%` | **`$0.00`** |
| **Cloud Run Service Requests** | `4,000` API calls (`40 req/session`) | `2,000,000` req | `0.2%` | **`$0.00`** |
| **Cloud Run Jobs Compute (`2 GiB / 1 vCPU`)** | `50` ingestion jobs (`20s`) + `1,440` lightweight 5s no-op sweeps (`7,200s`? Note: better to hit lightweight API `/internal/reconcile-jobs` or run sweep every `2h` = `360 × 5s = 1,800s`) -> Total **`2,800 vCPU-s` / `5,600 GiB-s`** | `240,000` vCPU-s / `450,000` GiB-s | `1.2%` / `1.2%` | **`$0.00`** |
| **Cloud Run Internet Egress** | `4,000 × 25 KB` JSON = `~100 MB` (`0.093 GiB`) *(files go direct browser ↔ S3)* | `1.0 GiB` (NA Premium) | `9.3%` | **`$0.00`** |
| **Container Registry (`ghcr.io` public OR 1 trimmed AR tag)** | `0 GiB` (if `ghcr.io`) or `~0.32 GiB` (`1` trimmed AR tag) | `0.5 GiB` (AR) | `0%` or `64%` | **`$0.00`** |
| **Cloud Logging** | `~100 MB` structured logs (`INFO`) | `50 GiB` | `0.2%` | **`$0.00`** |
| **Cloud Scheduler** | `1` watchdog job (every `2h`, `360` runs/mo) | `3` jobs/billing acct | `33%` | **`$0.00`** |
| **Upstash Redis Free (`rediss://`)** | `~7,000` commands (`AUTH` JTI + rate-limit + ARQ burst + cache invalidation) | `500,000` cmds | `1.4%` | **`$0.00`** |
| **Vercel Staging + Railway Postgres & S3** | Existing staging allocations | Free/Trial quotas | Well under caps | **`$0.00`** |

> **Important Watchdog Tuning Note Found by Simulation:** Running a `2 GiB / 1 vCPU` Cloud Run Job sweep every `30m` (`1,440` cold starts × `5s` = `7,200s`) still uses only `~3.2%` of the `225,000s` Job allowance, and running the sweep via an **every-2-hour Cloud Scheduler HTTP ping** against the Cloud Run Service's internal reconciliation check (only triggering a Cloud Run Job **if** stale jobs actually exist in PostgreSQL!) eliminates unnecessary Job container boots (`0` wasted Job seconds!).

---

## Summary of Required Prerequisites Before Implementation (On User Approval)

1. Confirm acceptance of **`CONDITIONALLY FREE WITH BILLING RISK`** (card-backed GCP billing account protected by Cloud Run Spend Cap + `max-instances=1` + `ENABLE_PUBLIC_DEMO=false` until verified + Artifact Registry `<= 1` image tag cleanup or `ghcr.io` image).
2. Confirm Redis TLS strategy: provision a `$0` **Upstash Redis Free (`rediss://`)** endpoint for cross-cloud TLS transport security while keeping existing Railway `Postgres` (`postgres-ssl:18`) and `cloudpulse-billing-staging` S3 Bucket intact.
3. Authorize minimal implementation changes (~30–50 LOC: `--burst` Job runner + Cloud Run Jobs API trigger + internal OIDC/token watchdog reconcile hook + prod-trimmed `backend/Dockerfile` image).
