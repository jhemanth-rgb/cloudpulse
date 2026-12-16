# CLOUDPULSE — Strict Absolute ₹0 Deployment Investigation

**Date:** 2026-12-15  
**Scope:** Investigation & architectural verdict ONLY (zero code changes, zero account creation, zero provisioning, zero Git/DNS/env edits).  
**Financial Policy:** **ABSOLUTE ₹0 SPENDING — NO BILLING RISK.** Any tier that accepts a payment card and can automatically bill overages, or relies on expiring trial credits, fails this policy.  
**Preserved Assets:**
- Frontend: `https://cloudpulse-staging.vercel.app` (Vercel Hobby `$0/mo`, untouched)
- Railway `cloudpulse-staging` (`Postgres` `postgres-ssl:18`, `Redis` `redis:8.2`, Bucket `cloudpulse-billing-staging`) & unrelated `virtuous-adaptation`: untouched
- Explicitly Excluded: Google Cloud Run, Azure Container Apps, Oracle Cloud, Railway upgrades/multi-account workarounds, Fly.io, AWS EC2, and any paid plan.

---

## Final Verdict

**`NOT SAFE FOR ABSOLUTE ₹0`** *(for the current persistent `arq` container architecture combined with preserving the Trial-dependent 2-project Railway staging database/Redis/bucket)*

Two verified, unyielding facts drive this verdict:
1. **No strictly cardless, auto-charge-free container PaaS (`Render`, `Koyeb`, `Back4App`) can physically run CLOUDPULSE's Python data stack (`polars`, `duckdb`, `pyarrow`, `statsforecast`, `pandas`) plus persistent `arq` background workers without OOM (`<= 512 MiB` RAM limits vs measured `408.6 MiB` `uvicorn` RSS + `303.6 MiB` `arq` RSS + `288.4 MiB` peak Polars/StatsForecast workload RSS).** Northflank Developer Sandbox requires a credit card and auto-bills PAYG outside `512 MiB` / `2`-service bounds, disqualifying it under strict zero-billing-risk rules.
2. **The preserved Railway staging workspace (`cloudpulse-staging`) is itself trial-dependent:** `get-bill` confirms `J.Hemanth's Projects` is on Railway's **30-day Trial** across **2 projects / 5 services** (`3` in `virtuous-adaptation` + `2` in `cloudpulse-staging`). Once the 30-day Trial expires, Railway's permanent Free Plan restricts accounts to **`1` project with up to `3` services (`0.5 GB` RAM)** and stops excess services — violating Requirement #7 (*"no trial-dependent resources"*).

A **strictly hard-capped `₹0.00` (zero-card) split architecture** IS financially safe **only if** you accept replacing continuous `arq` polling with serverless **`vercel-queue`** inside a separate **Vercel Hobby** backend project (`2 GB RAM`, Public Beta `Large Functions`), using **Upstash Redis Free** for TLS (`rediss://`), and later migrating the DB/object storage off Railway's expiring Trial onto **Neon Postgres Free (`1 GB`, no card)** + **Vercel Blob Hobby**. That compromise is detailed transparently in Section 6.

---

## 1. Empirical Memory & Dependency Baseline

Measured directly inside running local CLOUDPULSE containers (`linux/aarch64`, identical codebase/dependencies as `linux/amd64`):

| Metric | Measured Value |
| :--- | :--- |
| **`cloudpulse-backend:latest` Image Size** | `1.73 GB` uncompressed (`380 MB` compressed content) |
| **`/usr/local/lib/python3.12/site-packages`** | `1.1 GB` total (`~850–950 MB` production-only after stripping `[dev]` tools `pytest`/`mypy`/`ruff`) |
| **Top Runtime Packages (`site-packages`)** | `_polars_runtime_32` (`163.9 MB`), `pyarrow` (`137.1 MB`), `scipy` (`111.0 MB`), `pandas` (`68.8 MB`), `statsmodels` (`58.0 MB`), `_duckdb` (`52.1 MB`), `numpy` (`60.2 MB` combined), `botocore` (`22.5 MB`), `sqlalchemy` (`22.4 MB`), `uvloop` (`16.0 MB`), `cryptography` (`14.2 MB`), `asyncpg` (`14.1 MB`) |
| **Idle Container RSS (`docker stats`)** | API `339.1 MiB` + Worker `126.4 MiB` = **`465.5 MiB`** combined idle |
| **Active `VmRSS` (`/proc/<pid>/status`)** | `uvicorn`: **`408.6 MiB`** (`418,368 kB`) / `arq`: **`303.6 MiB`** (`310,904 kB`) = **`712.2 MiB` combined** |
| **50k-Row Polars + DuckDB + AutoETS Workload (`ru_maxrss`)** | **`288.4 MiB`** (`295,332 KiB`) single-script isolated peak RSS |

**Conclusion from Measurements:** Any `256 MiB` or `512 MiB` container runtime (`Render`, `Koyeb`, `Northflank nf-compute-20`, `Back4App`, post-trial `Railway Free`) leaves zero safety margin above `408.6 MiB` `uvicorn` RSS and risks OOM termination on real ingestion or forecasting requests.

---

## 2. Official Free-Tier Evaluation (Caps, Cards, Suspension & Auto-Billing)

| Platform | Official Free Limits & RAM | Card Required? | Exceeding Limits Behavior | Automatic Billing Risk? | Fits CLOUDPULSE (`>= 1 GiB` + Jobs)? | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Northflank (Developer Sandbox)** | `2` services, `2` jobs, `1` addon; free compute `nf-compute-10` (`256 MiB`/`0.1 vCPU`) / `nf-compute-20` (`512 MiB`/`0.2 vCPU`); always-on (no sleep) | **Yes** (mandatory card verification) | Scaling to `nf-compute-50` (`1 GB`), extra services/volumes/egress triggers PAYG | **YES** (bills card per second on PAYG if free sandbox bounds exceeded) | **No** (`512 MiB` free ceiling OOMs + card-billing risk) | **Rejected** |
| **Render (Free Web Service)** | `512 MiB` RAM, `<1` shared vCPU, `750 hrs/mo`, `5 GB`–`100 GB` bandwidth bounds; sleeps `15m` (~60s wake); **0 free workers**, **0 free cron jobs (`$1/mo`)** | **No** | **Suspends free services** until next billing cycle; never auto-charges without card | **No** (strict `$0` without card) | **No** (`512 MiB` RAM OOMs + zero free workers/cron) | **Rejected** |
| **Koyeb (Free Tier)** | `1` Free instance (`512 MiB` RAM, `0.1 vCPU`, `2 GB` SSD); sleeps `1h`; **workers disallowed**; no custom domain | Usually **Yes** (~`$29` verification hold) | Free instance capped; paid instance tiers / excess bandwidth bill monthly | **YES** (auto-charges card if non-free tiers/overages triggered) | **No** (`512 MiB` RAM + no workers + card hold) | **Rejected** |
| **Back4App Containers** | `256 MiB` RAM, `0.25 vCPU`, `100 GB` transfer | **No** | Pauses/suspends at quota | **No** | **No** (`256 MiB < 408.6 MiB` idle `uvicorn` RSS) | **Rejected** |
| **Vercel Hobby (Separate Backend Project)** | Fixed **`2 GB` RAM / `1 vCPU`**, `300s` maxDuration (Fluid Compute), `4 CPU-hrs/mo` Active CPU, `360 GB-hrs` memory, `1M` reqs, `1M` **Vercel Queues** ops/mo, **`5 GB` Python bundle** (`VERCEL_SUPPORT_LARGE_FUNCTIONS=1` beta) | **No** | **Hard pause (`503 DEPLOYMENT_PAUSED`)** for remainder of 30-day rolling window; **never auto-charges** | **No** (`$0` hard-enforced) | **Conditionally Yes** — requires replacing `arq` polling with `vercel-queue` push consumer, relies on Beta flags, strictly **non-commercial** ToS | **Best Strict-₹0 Compute Path (With Compromises)** |
| **GitHub Actions (Worker Only)** | `ubuntu-latest` `7 GB` RAM (`2`–`4` vCPU); `2,000 min/mo` private repos (unlimited public) | **No** (default spend limit `$0`) | **Jobs fail/blocked at `2,000` min** if spend limit stays `$0` | **No** (strict `$0` budget default) | **Partial (Batch Only)** — `15–60s+` dispatch latency makes it poor for interactive uploads | **Batch-Only Supplement** |
| **ClawCloud Run** | `$5/mo` recurring credit (`GitHub >= 180d`), up to `8 GB` ceiling (`1 GB / 0.5 vCPU` within `$5` credit) | **No** | Pauses/scales down when `$5` spent | Low (`$0` cardless), small-PaaS SLA risk | Borderline (`1 GB` tight for combined API+Worker; unverified long-term reliability) | **Not Recommended** |
| **Hugging Face / Cloudflare Containers / Deno Deploy** | HF Docker requires `$9/mo` PRO (`402` on free); CF Containers require `$5/mo` Workers Paid; Deno Deploy is V8 JS/TS only | N/A | Paid subscription / incompatible runtime | Paid subscription required | **No** | **Rejected** |
| **Railway (Preserved Workspace / 2nd Account)** | Existing Trial (`2` projects, `5` services) stops at 30d; permanent Free = `1 project, 3 services, 0.5 GB RAM, idle sleep`; 2nd account violates AUP | No (Trial/Free) | Stops at `$5`/30d trial expiry or monthly limit | No (without card), **BUT trial-dependent & AUP blocks multi-account** | **No** (`0` free slots now + `0.5 GB` post-trial RAM + Trial dependency) | **Rejected** |

---

## 3. Evaluating Splitting API, Worker & Scheduled Processing at ₹0

1. **Separating API and Persistent Worker on Cardless Containers:** Fails because no strictly hard-capped cardless PaaS offers `>= 1 GiB` RAM containers (`Render`/`Back4App` are `256–512 MiB` and lack free workers).
2. **Splitting API + Serverless Push Queue (`Vercel Hobby` + `vercel-queue`):**
   - **API Project (Separate from Frontend Project):** Runs FastAPI (`Python 3.12`) on Hobby Standard (`2 GB RAM / 1 vCPU`, `300s` Fluid Compute, `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` allowing up to `5 GB` uncompressed vs our `~900 MB` prod Python deps).
   - **Worker Replacement (`vercel-queue` Python SDK):** Instead of an idle `arq` polling daemon, `/api/v1/ingestion/complete` commits `BillingImportJob(status="queued")` in Postgres and calls `vercel.queue.QueueClient().send("billing-imports", payload, idempotency_key=...)`. A dedicated `2 GB / 300s` Python consumer route receives push deliveries with at-least-once guarantees and automatic exponential retries (within Hobby's `1,000,000` free queue operations/month).
   - **Scheduled Processing (`Vercel Schedules` / `GitHub Actions`):** Hobby allows only `2` Vercel Cron jobs limited to once per day (`1x/day`), whereas a `₹0` `$0`-spend-limited GitHub Actions cron (every 6h on public or `2,000 min/mo` private quota) or manual admin trigger can run orphaned-job Postgres reconciliation cleanly without polling loops.
3. **Can CLOUDPULSE Shrink Safely Without Removing Core Features?**
   - Stripping `[dev]` packages (`pytest`, `mypy`, `ruff`, `bandit`, `pip-audit`) shrinks `site-packages` by ~`100–150 MB` on disk cleanly with **zero feature loss**.
   - **Cannot shrink below `512 MiB` RAM** without removing `polars`, `duckdb`, `pyarrow`, and `statsforecast` (which directly implement ingestion, PVM attribution, forecasting, and simulation — explicitly prohibited by *"without removing essential features"*).

---

## 4. Database, Redis & Object Storage Connectivity Under Strict ₹0

1. **Preserved Railway Staging PostgreSQL (`postgres-ssl:18`):**
   - **Works temporarily during 30-day Trial** over Railway TCP Proxy (`postgresql+asyncpg://cloudpulse_app:<pw>@<host>:<port>/railway?ssl=require`, `db_pool_size=3`, `NOBYPASSRLS` + `FORCE RLS`).
   - **Trial Expiry Limitation:** When the 30-day Trial ends on `J.Hemanth's Projects` (`2` projects, `5` services), Railway's permanent Free Plan (`1 project, 3 services`) will suspend excess resources.
   - **Permanent Cardless Hard-Cap Equivalent (if Railway Trial pauses):** **Neon Postgres Free** (`$0/mo`, **no credit card**, **`1 GB` storage**, `100 CU-hours/mo`, `5 GB` egress, native TLS `ssl=require`, suspends compute at limit and never auto-charges).
2. **Redis Connectivity & TLS Gap (`Railway Redis` vs `Upstash Redis Free`):**
   - Preserved Railway `Redis` (`redis:8.2`) exposes plaintext port `6379` over TCP Proxy with **no TLS**. Passing JWT revocation keys, rate-limit calls, and job data unencrypted over public internet compromises security.
   - **Upstash Redis Free (`$0/mo`, no credit card):** Native TLS (`rediss://`), `500,000` commands/mo, `250 MB`, hard-throttled/suspended at cap (`0` auto-billing). With push-based queues (no `0.5s` `arq` polling loop), total monthly auth + rate-limit + cache invalidation commands sit around `5,000–10,000` commands/mo (`< 2%` of free cap).
3. **Preserved Railway Staging S3 Bucket (`cloudpulse-billing-staging`):**
   - Works over HTTPS (`https://t3.storageapi.dev`, `S3_ADDRESSING_STYLE=virtual`, `S3_REGION=auto`) with direct browser presigned PUT/GET URLs (bypassing Vercel's `4.5 MB` function payload cap cleanly!). Same Railway Trial caveat applies at 30 days; permanent cardless `$0` fallback is **Vercel Blob Hobby** (hard-capped, no credit card, never auto-charges).

---

## 5. Strict Safety Assessment & Smallest Honest Compromises Required

| Requirement | Preserved Railway Trial + Unmodified `arq` Stack | Split Vercel Hobby (`CloudPulse-API`) + `vercel-queue` + Upstash TLS + Preserved Railway DB/S3 | Same + Neon/Vercel Blob After Railway Trial |
| :--- | :--- | :--- | :--- |
| **Absolute ₹0 / Zero Card Billing Risk** | Fails compute (`0` slots; other hosts need card or OOM) | **PASS** (Vercel Hobby + Upstash + non-paid Railway = `₹0` worst-case) | **PASS** (100% cardless permanent free tiers) |
| **Preserves Existing Vercel Frontend** | N/A | **PASS** (`cloudpulse-staging` untouched; separate API project) | **PASS** |
| **FastAPI + Full Python ML/Data Stack (`~900 MB` prod, `2 GB` RAM)** | **FAIL** on `512 MiB` cardless containers | **PASS** (`2 GB RAM`, `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` beta) | **PASS** |
| **Background & Durable Jobs** | **FAIL** (`0` free persistent worker containers) | **Requires ~50 LOC adapter** (`arq` polling -> `vercel-queue` push consumer) | **Requires ~50 LOC adapter** |
| **No Trial-Dependent Resources** | **FAIL** (Railway `2-project / 5-service` Trial expires at 30d) | **FAIL** while data sits on Railway Trial | **PASS** (Neon + Upstash + Vercel Hobby are permanent free) |
| **Commercial Readiness** | No | **No** (Vercel Hobby is strictly non-commercial; pauses on `4 CPU-hr/mo` cap) | **No** (portfolio/staging only) |

---

## 6. Conclusion & Recommended Path Forward

- **Honest Verdict (`NOT SAFE FOR ABSOLUTE ₹0` as-is):** No zero-billing-risk, cardless platform can host CLOUDPULSE's unmodified persistent `arq` worker + Docker API container alongside a trial-free Railway multi-project stack. I do **not** recommend forcing CLOUDPULSE onto `512 MiB` containers (`Render`, `Koyeb`, `Northflank`) or card-backed auto-billing clouds (`GCP`, `Azure`, `Fly.io`), as doing so compromises stability or violates your `₹0` financial guarantee.
- **Smallest Viable Compromises for a True `₹0` Hard-Capped Staging / Recruiter Demo:**
  1. Keep `https://cloudpulse-staging.vercel.app` untouched as the frontend.
  2. Deploy the FastAPI backend + ingestion consumer as a **separate non-commercial Vercel Hobby Python project** (`2 GB RAM / 1 vCPU`, `300s` Fluid Compute, `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` beta) paired with **Vercel Queues (`vercel-queue`)** (~50 LOC queue adapter keeping `arq` intact for local Docker Compose) and **Upstash Redis Free (`rediss://` TLS)**.
  3. Connect over TLS to preserved Railway `Postgres` (`cloudpulse_app` `NOBYPASSRLS`) and `cloudpulse-billing-staging` S3 Bucket **now**, while planning migration to **Neon Postgres Free (`1 GB`, no card)** + **Vercel Blob Hobby** before Railway's 30-day Trial expires.
  4. **Or**, keep full-fidelity E2E demos running locally via Docker Compose (`44/44` pytest + `4/4` Playwright verified) while keeping `https://cloudpulse-staging.vercel.app` live as the public frontend shell until non-trial hosting budget exists.

Stopped here as instructed. Awaiting your decision before modifying any code, accounts, or infrastructure.

---

## Implementation Status Addendum (December 15, 2026)

Subsequent local remediation stages (Priorities 1–3) have implemented code-level support preserving the local Docker Compose workflow (`Postgres 16` + `Redis 7` + `MinIO` + `ARQ`) while preparing the codebase for cardless staging if later authorized:
- **Priority 1:** Fail-closed Redis JWT revocation checks (`HTTP 503 AUTH_REVOCATION_UNAVAILABLE`).
- **Priority 2:** Provider-selectable `JOB_RUNNER_MODE=arq|vercel_queue` ([QUEUE_DISPATCH_ARCHITECTURE.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/QUEUE_DISPATCH_ARCHITECTURE.md)).
- **Priority 3:** Neon PgBouncer `-pooler` `asyncpg` normalization (`statement_cache_size=0`, `DB_USE_NULL_POOL`, direct `MIGRATION_DATABASE_URL` guard) and private `VercelBlobStorageBackend` (`vercel-blob==0.6.4`), noting that browser presigned URLs are unsupported in Python `vercel-blob` and fail cleanly with `HTTP 501` until a future BFF `@vercel/blob/client` route or proxy upload is added ([PERSISTENT_STAGING_ARCHITECTURE.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/PERSISTENT_STAGING_ARCHITECTURE.md)). Live cloud provisioning remains unexecuted.
