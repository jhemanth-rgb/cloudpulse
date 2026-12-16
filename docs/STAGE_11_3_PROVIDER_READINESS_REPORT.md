# CLOUDPULSE — Stage 11.3 Zero-Cost Provider Readiness Validation Report

**Date:** December 15, 2026  
**Branch:** `stage-11-serverless-compat` (`main` untouched @ `2b5e5c7`)  
**Mode:** Strictly Read-Only Validation (zero accounts created, zero resources provisioned, zero deployments triggered, zero env/billing changes, zero commits/pushes).  
**Financial Policy:** Absolute **₹0.00 / $0.00** spending; non-commercial portfolio & recruiter demonstration only.

---

## Final Architecture Decision

# **CONDITIONALLY APPROVED**

The proposed zero-cost architecture (**Vercel Hobby Frontend + Vercel Hobby Python Large Functions + Vercel Queues + Neon Free PostgreSQL + Upstash Free Redis + Private Vercel Blob**) satisfies **strict ₹0.00 cardless financial safety** and matches CLOUDPULSE's Stage 11.2 codebase technically. However, full production cutover is **conditionally gated** on:

1. **Mandatory Pre-Cutover Build Gate (No Billing Required):** Empirically confirming in an authorized, cardless Vercel Hobby deployment (`rootDirectory: "backend"`) that **Vercel Large Functions (Public Beta)** (`VERCEL_SUPPORT_LARGE_FUNCTIONS=1`) accepts CLOUDPULSE's **`825.29 MiB`** Python bundle without requiring Pro upgrade or hitting Hobby build-time limits (since GA Python caps at `500 MB`).
2. **Strict Non-Commercial Scope & Quota Guardrails:** Operating solely as a synthetic recruiter demo / portfolio showcase (Vercel Hobby prohibits commercial multi-tenant SaaS), keeping `ENABLE_PUBLIC_DEMO=false` until live provider smoke checks pass, and accounting for Hobby rolling hard-pauses (`4 Active CPU-hrs/mo`), Vercel Blob `2,000` Advanced Ops/mo, and Upstash Free's ~30-day inactivity deletion policy.

---

## 1. Vercel Account & Project Inspection (Read-Only MCP + Official Docs)

| Check | Verified Read-Only Finding | Compliance Status |
|---|---|---|
| **Authenticated Account & Plan** | `get_auth_user`: username `jhemanth112006-3708`, `billing.plan: "hobby"`, `billing.status: "active"`, `dataCache.excessBillingEnabled: false`, Team `ABPFF` (`team_3cRcatya5BrNqW38BJUan3xo`). | **PASS (₹0 Hobby Active)** |
| **Existing Staging Project** | `get_project` + `list_deployments`: `cloudpulse-staging` (`prj_RGTLpHALmgx5gLBEyUWA6iNxnqgv`), Next.js (`nodeVersion: 26.x`), domains `cloudpulse-staging.vercel.app` et al., latest `READY` deployment on `main` @ `2b5e5c7`. Existing account project count = `2` (`cloudpulse-staging`, `nexus-ai`). | **PASS (Preserved Untouched)** |
| **Python Standard vs `825.29 MiB` Bundle** | GA Python limit = **`500 MB`** uncompressed; CLOUDPULSE runtime = **`825.29 MiB`** (`77` pkgs = `824.64 MiB` + `0.65 MiB` `app/`). Fails GA cap by `~365 MB`. | **FAIL GA / REQUIRES BETA GATE** |
| **Large Functions (`5 GB` Beta) on Hobby** | Official Vercel docs confirm Fluid Compute **Large Functions (Public Beta)** supports **`5 GB`** uncompressed on Hobby/Pro/Enterprise (`VERCEL_SUPPORT_LARGE_FUNCTIONS=1`, auto-enrolled on new projects, `2 GB` RAM / `1 vCPU`, `300s` maxDuration on Hobby). Untested locally without deploy. | **UNVERIFIED GATE (Conditional)** |
| **Vercel Queues on Hobby** | Official docs: **Public Beta** across Hobby (`1,000,000` Queue API ops/mo, `4 KiB` chunks, `2x` multiplier on idempotency-key sends & maxConcurrency push, `100 MB` max payload, `60s–7d` retention). Hard block/pause on overage. | **PASS (Beta Caveat)** |
| **Private Vercel Blob on Hobby** | Official docs: Included free on Hobby (**`1 GB`** storage, **`10K`** Simple ops/mo, **`2K`** Advanced ops/mo, shares **`100 GB`** Fast Data Transfer pool). Private stores & short-lived client-tokens supported natively. | **PASS (Strict 2K Put/Copy Cap)** |
| **Vercel Cron Jobs on Hobby** | Official docs: Up to `100` crons/project, **once-daily max frequency** (`±59 min` window), **Production deployments only**, always issues **`GET`** with `Authorization: Bearer <CRON_SECRET>`. Stage 11.2 fixes in [`router.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/router.py#L102-L135) now match cleanly. | **PASS** |
| **Hobby Non-Commercial Policy** | Hobby strictly allows personal projects / portfolio / recruiter demonstrations; commercial SaaS or paying external customers violates Hobby Terms. | **CONDITIONAL (Non-Commercial Only)** |

---

## 2. Neon PostgreSQL Free Readiness Audit

- **Verified Quotas (`neon.com`):** `$0/mo`, **no credit card**, **`1 GB`** storage per project, **`100 CU-hours/mo`** compute (autoscales up to `2 CU` / `8 GB` RAM), **`10`** branches/project, **`5 GB/mo`** public egress, **`10,000`** pooled concurrent connections (`-pooler`). Overages suspend/restrict the resource rather than charging.
- **Autosuspend & Latency Impact:** Scales to zero after **`5 minutes`** of inactivity; cold wake adds ~0.5–2s to the first request after idle periods (compatible with CLOUDPULSE `timeout` configs and [`database.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/database.py#L33-L100)).
- **PostgreSQL 16 Security & Schema Compatibility:**
  - `pgcrypto` (used in Alembic [`0001`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/alembic/versions/20261210_0001_stage3_core_foundation.py#L74)) is supported on Neon Free.
  - Current CLOUDPULSE local database footprint measured via `pg_database_size('cloudpulse')`: **`34,536,471` bytes (`~32.9 MiB` / `34.5 MB`)**, consuming **`3.3%`** of Neon Free's `1 GB` cap (compressed `pg_dump` = `1.2M`).
  - **CRITICAL ROLE ISOLATION REQUIREMENT:** Neon's default `neondb_owner` and UI-created roles inherit `neon_superuser` (`BYPASSRLS`). Therefore, [`bootstrap_roles.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/bootstrap_roles.py) **must** execute via direct SQL on `MIGRATION_DATABASE_URL` (direct non-`-pooler` endpoint, enforced in [`config.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/config.py#L162-L167)) to create `cloudpulse_app` with explicit `NOSUPERUSER NOBYPASSRLS`. Runtime `DATABASE_URL` targets `-pooler` with automatic `statement_cache_size=0` and `DB_USE_NULL_POOL=true` + transaction-local `set_config('app.current_tenant_id', ..., true)` under `FORCE ROW LEVEL SECURITY` (`19` tables) and `SECURITY DEFINER` helpers.

---

## 3. Upstash Redis Free Readiness & Monthly Workload Estimate

- **Verified Quotas (`upstash.com`):** `$0/mo`, **no credit card** (adding a card converts/upgrades to Pay-as-You-Go!), **`500,000` commands/mo**, **`250 MB`** storage, **`10 GB/mo`** bandwidth, **`10,000`** max concurrent connections, **`10 MB`** max request size, **`10,000` tps**, mandatory TLS (**`rediss://`**).
- **Codebase Command Audit (`backend/app/`):**
  - `GET`: auth revocation check (`cp:v1:revoked:{jti}` in [`dependencies/auth.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/dependencies/auth.py#L70)) -> **fail-closed `503 AUTH_REVOCATION_UNAVAILABLE`** on Upstash error/quota exhaustion.
  - `SETEX`: token revocation on logout ([`auth/service.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/auth/service.py#L273)).
  - `SCAN`: `scan_iter(match=..., count=100)` + `DELETE` cache invalidation ([`pipeline.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/pipeline.py#L477-L482)).
  - `EVAL`: Lua atomic rate-limit counter (`INCR` + conditional `EXPIRE` in [`rate_limit.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/rate_limit.py#L48-L53)). Note Upstash bills `1 + inner calls` = **3 cmds** on window open, **2 cmds** per hit thereafter.
  - Idle Health Checkbacks: Disabled in serverless mode (`effective_redis_health_check_interval = 0` when `JOB_RUNNER_MODE=vercel_queue`), cutting idle `PING` traffic to `0`.
- **Quota Exhaustion & Inactivity Rules:** Exceeding `500,000` commands rejects calls with `ERR max requests limit exceeded` (**zero charges**). **Operational Warning:** Upstash Free automatically deletes databases after **~30 days of zero traffic** (email notices ~15d / +7d); periodic demo visits or readiness pings prevent reclamation.
- **Estimated Monthly Workload (`300` Recruiter Demo Sessions/mo + `50` File Imports/mo):**
  - Explore Demo (`250` sessions × `[3 cmds rate-limit + 20 authenticated GET revocation checks + 3 simulator Lua cmds]`): `~6,500` cmds
  - Standard Auth/Onboarding (`50` sessions × `[10 auth/presign Lua cmds + 20 GET checks + 1 SETEX logout]`): `~1,550` cmds
  - Ingestion Cache Invalidations (`50` imports × `[~3 SCAN + DEL]`): `~200` cmds
  - Health/Readiness Checks (`~1,000` explicit `PING`s, `0` idle background PINGs): `~1,000` cmds
  - **Total Monthly Redis Demand:** **`~9,250` commands/mo (`1.85%` of `500,000` Free limit)** (~`18.5%` even at `10x` traffic).

---

## 4. Private Vercel Blob Readiness Audit

- **Verified Capabilities:** Private Blob stores are included on Hobby, enforcing server-side auth (`stream_blob(..., access="private")`, `501 PRESIGNED_URL_UNSUPPORTED` on browser S3 presign GET/PUT).
- **Client-Token Upload Security:** Next.js BFF [`blob-upload/route.ts`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/src/app/api/bff/v1/ingestion/blob-upload/route.ts) validates session cookies + CSRF + Origin, obtains tenant-scoped path via FastAPI `/api/v1/ingestion/uploads/authorize-client`, and mints a **5-minute, single-pathname** (`orgs/{org_id}/staging/{upload_id}/{safe_name}`), `addRandomSuffix: false` client token from `BLOB_READ_WRITE_TOKEN`. Stage 11.2 wired real SDK timeouts (`httpx2.Timeout`) and chunk/cancel cleanup into [`storage.py`](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/storage.py#L315-L600).
- **Quota Reality Check (`2,000` Advanced Ops/mo):** Each `put()`, `copy()`, or multipart part counts as an Advanced Op. At `~3–5` Advanced Ops per billing import (upload + raw archive + canonical Parquet), Hobby Free covers **~400–650 full billing file ingestions/mo** cleanly before tripping the hard 30-day lockout (zero billing risk).

---

## 5. Financial Safety Audit Matrix

| Service | Payment Card Required? | Billing Activation Required? | Automatic Charges Possible? | Behavior on Limit Exceeded | Free Expiry / Reclamation | Beta Withdrawal Risk | Verdict |
|---|---|---|---|---|---|---|---|
| **Vercel Hobby (Compute/Cron)** | No | No | **No** | Hard pause (`503 DEPLOYMENT_PAUSED`, rolling 30d window) | Permanent (non-commercial) | **High** (`Large Functions` + `Queues` are Public Beta) | **SAFE ₹0** |
| **Vercel Queues (Hobby)** | No | No | **No** | Pauses/blocks ops until cycle reset | Tied to Hobby | **Medium** (Public Beta API/quotas) | **SAFE ₹0** |
| **Private Vercel Blob (Hobby)** | No | No | **No** | Hard block (`30d` rolling lockout) | Tied to Hobby | Low (GA Blob, Hobby quota-bound) | **SAFE ₹0** |
| **Neon Free PostgreSQL** | No | No | **No** | Suspends compute/writes until quota reset | Permanent (`1 GB`, `100 CU-hrs/mo`) | Low (GA Postgres 16) | **SAFE ₹0** |
| **Upstash Redis Free** | No (do NOT add card) | No | **No** | Rejects cmds (`ERR max requests limit exceeded`) | **~30d zero-traffic auto-delete** | Low (GA service) | **SAFE ₹0** |
| **Railway Trial (Current Staging)** | No | No | **No (Trial)** | **Suspends immediately at trial end** | **Imminent (`96.2%` of Dec 8–15 cycle)** | N/A (Temporary Trial) | **EXPIRING** |

---

## 6. Existing Infrastructure Preservation (Read-Only Verified)

- **Railway (`J.Hemanth's Projects` / `cloudpulse-staging` `8068fa0b-fd0e-4638-ac32-de82e9f6e090`):**
  - `get-bill`: **Trial plan**, period **`2026-12-08 → 2026-12-15` (`96.2%` elapsed)**, `$0.31` usage covered by `-0.31` credits (`$0.00` invoiced, `$5.00` credits left). Services `Postgres` and `Redis` + bucket remain untouched and healthy (`environment-status`: 0 issues).
  - **Trial Implication:** Because this trial cycle closes imminently (Dec 15) and workspace exceeds Railway's permanent Free cap (`1` project / `3` services across workspace), Railway staging services will suspend rather than remain permanently free — motivating controlled migration onto Neon Free + Upstash Free + Vercel Blob.
- **Vercel (`cloudpulse-staging` `prj_RGTLpHALmgx5gLBEyUWA6iNxnqgv`):** Completely untouched (`READY` on `main` @ `2b5e5c7`, `https://cloudpulse-staging.vercel.app`).
- **Preservation & Recovery Baseline:** Local Docker dataset verified clean via `./scripts/backup_and_restore.sh` (`/tmp/cloudpulse-backups/cloudpulse-20261215T171420Z.dump`, `1.2M`, `27` orgs, `24` users, `967` canonical cost records, `19` `FORCE RLS` tables, Alembic `20261215_0008`).

---

## 7. Migration Prerequisites & Rollback Plan (When Authorized)

### Migration Prerequisites (Ordered Checklist — Not Yet Executed)
1. **Isolated Backend Build Gate First:** Connect a **separate** Vercel Hobby project (`rootDirectory: "backend"`, `VERCEL_SUPPORT_LARGE_FUNCTIONS=1`, `ENABLE_PUBLIC_DEMO=false`) and verify the `825.29 MiB` Python bundle + `vercel_subscriber` build succeeds cleanly with **$0 billing enabled**. *(If rejected by Hobby, halt Vercel backend path immediately without touching existing frontend.)*
2. **Cardless Persistence Provisioning:** Create **Neon Free** Postgres project (`pgcrypto` verified), **Upstash Free** Redis (`rediss://`, **never attach a credit card**), and **Private Vercel Blob** store (`BLOB_ACCESS=private`).
3. **Database Bootstrap & Schema:** Export current data (using direct non-`-pooler` connection), run `alembic upgrade head` (`20261215_0008`) on `MIGRATION_DATABASE_URL`, run `python -m app.core.bootstrap_roles` to create `cloudpulse_app` (`NOBYPASSRLS NOSUPERUSER`), and verify `19` `FORCE RLS` tables + row counts + financial checksums.
4. **Live Smoke Validation (`ENABLE_PUBLIC_DEMO=false`):** Validate `/api/v1/health`, `/ready` (`Neon` + `Upstash rediss://`), Private Blob `blob-upload` + `stream_blob`, Vercel Queues push import idempotency, `GET /api/v1/internal/ingestion/reconcile-stale` with `CRON_SECRET`, and tenant isolation before switching `ENABLE_PUBLIC_DEMO=true`.

### Zero-Loss Rollback Plan
- **Application Code:** `main` remains pinned cleanly at `2b5e5c7`; Stage 11–11.3 changes remain isolated on `stage-11-serverless-compat`.
- **Frontend / Traffic:** Vercel `cloudpulse-staging` retains instant rollback to `dpl_J6QE4gYF1KtfRV8C63ckEYXZChZs` (`2b5e5c7`) and original `BACKEND_INTERNAL_URL`.
- **Database & Storage:** Local Docker PostgreSQL + SHA-256 verified custom dump (`/tmp/cloudpulse-backups/cloudpulse-20261215T171420Z.dump`) and existing Railway staging services remain completely unmodified throughout migration until verified.
