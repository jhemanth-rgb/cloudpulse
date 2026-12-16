# CLOUDPULSE — Stage 12 Final Staging Deployment Report

**Date:** 2026-12-16  
**Target Branch:** `stage-11-serverless-compat`  
**Main Branch (`2b5e5c7d3af0313bd4d5b5f004d6b94717694bcb`):** Unchanged  
**Production Deployment (`dpl_J6QE4gYF1KtfRV8C63ckEYXZChZs` / `https://cloudpulse-staging.vercel.app`):** Untouched (not promoted pending review)  
**Final Readiness Verdict:** **`2. DEPLOYED WITH DOCUMENTED LIMITATIONS`**

---

## 1. Executive Summary

CLOUDPULSE full-stack staging infrastructure has been integrated and verified end-to-end on the **Vercel Hobby Preview** environment (`https://cloudpulse-staging-git-stage-11-serverless-compat-abpff.vercel.app`) at **\$0.00 / ₹0 total platform cost** with zero payment methods added across Vercel, Neon, and Upstash.

The Next.js 16.5.1 BFF frontend and FastAPI Python 3.12 backend deploy cleanly together under **Vercel Services** (`vercel.json`), with the **317.0 MB** compressed Python serverless bundle accepted on Hobby via **Large Functions (Beta)** (`VERCEL_SUPPORT_LARGE_FUNCTIONS=1`). Live preview requests route over private Vercel Service Bindings (`BACKEND_INTERNAL_URL`) to FastAPI, which connects over TLS to **Neon PostgreSQL Free** (`cloudpulse_app`, `NOBYPASSRLS`), **Upstash Redis Free** (`rediss://`, `TLSv1.3`), and **Private Vercel Blob** (`cloudpulse-staging-blob`).

Per explicit Stage 12 guardrails:
1. Nothing was promoted to Production (`main` and `dpl_J6QE4gYF1KtfRV8C63ckEYXZChZs` remain untouched).
2. Neon PostgreSQL restored data (`27` organizations, `24` users, `967` canonical cost records, `19` FORCE RLS tables, Alembic `20261215_0008`) was kept strictly read-only and unmodified.
3. Railway source resources and the verified local backup remain untouched.
4. Vercel Queues Push Subscribers are empirically gated/unsupported under this Hobby Services configuration (`403: Subscribers are not enabled for this team` for `vercel.json` `subscribers`; `FastAPI` service compiles only `/fastapi`), so background queue consumer push delivery remains a documented limitation on Vercel Preview while the local Docker ARQ worker path stays preserved.

---

## 2. Final Architecture

```
Browser (HTTPS)
   │
   ▼
Vercel Edge / Routing (cloudpulse-staging Preview, iad1)
   ├── /api/v1/(.*), /health, /ready ──────────────────┐
   └── /(.*) ──► Next.js 16.5.1 ("frontend" service)   │
                    │  - 18 Node.js 26.x functions     │
                    │  - 34 static assets              │
                    │  - HttpOnly cookies + CSRF       │
                    │  - Private service binding:      │
                    │    BACKEND_INTERNAL_URL          │
                    └──────────────────────────────────┼──► FastAPI Python 3.12 ("backend" service)
                                                                │  - /fastapi (317.0 MB, Large Functions Beta)
                                                                │  - maxDuration: 300s, DB_USE_NULL_POOL=true
                                                                ├──► Neon PostgreSQL 16.16 (aws-us-east-1, -pooler TLS, cloudpulse_app NOBYPASSRLS)
                                                                ├──► Upstash Redis (us-east-1, rediss:// TLS 1.3, fail-closed JTI revocation)
                                                                └──► Private Vercel Blob (iad1, store_VXPQcCJyCRA1Cgz5, Private access)
```

Local development continues cleanly with Docker Compose (`cloudpulse-postgres`, `cloudpulse-redis`, `cloudpulse-minio`, `cloudpulse-backend`, `cloudpulse-worker` ARQ, `cloudpulse-frontend`).

---

## 3. Infrastructure and Provider Plans

| Component | Provider / Resource | ID / Name | Region | Plan | Billing / Card Status |
|---|---|---|---|---|---|
| Compute & Routing | Vercel Project (`ABPFF`) | `cloudpulse-staging` (`prj_RGTLpHALmgx5gLBEyUWA6iNxnqgv`) | `iad1` | **Hobby Plan · Active** | **\$0.00** · No payment methods added |
| Relational Database | Neon PostgreSQL 16.16 | `cloudpulse-staging` (`sparkling-bonus-25381182`) | `aws-us-east-1` | **Neon Free** (`free_v3`) | **\$0.00** · No card / no billing activation |
| Redis / Revocation | Upstash Redis | `cloudpulse-staging` (`533833a9-4594-405f-8649-fca6a115feda`) | `us-east-1` | **Free Tier** | **\$0.00** · No card / `noeviction` |
| Object Storage | Private Vercel Blob | `cloudpulse-staging-blob` (`store_VXPQcCJyCRA1Cgz5`) | `iad1` | **Hobby Included** | **\$0.00** · `Private` access (`Preview, Development` only) |
| Legacy Recovery Source | Railway (`staging`) | `8068fa0b-fd0e-4638-ac32-de82e9f6e090` (`Postgres` + `Redis`) | Railway | Existing preserved | Untouched (`Online`, 0 pending changes) |
| Local Dump Recovery | Local filesystem | `$HOME/cloudpulse-backups/cloudpulse-20261215T171420Z.dump` | Local | Local disk | Untouched · SHA-256 verified |

---

## 4. Deployment URLs & Git Commit Hashes

### Git State
- **`main` branch (untouched):** `2b5e5c7d3af0313bd4d5b5f004d6b94717694bcb` (`chore(release): Stage 10 pre-cutover release candidate`)
- **`stage-11-serverless-compat` verified code & config commit (`dpl_HK29iRKqjWdJ6mHw3LyEBRMhWCco`):** `cfc8cc11f7d8483f853af8785f098926b375e02` (`feat(stage-12): add Vercel Services config and staging security hardening`)
  - Intermediate queue test commits pushed to `stage-11-serverless-compat`: `b094513f63807ae4cff5ac7b69cba1f013d65859` (rejected by Vercel API `403` on top-level `subscribers`) and `76affc05edc03031d80914765f8e41e5238d5e1f` (`dpl_Hh99MYQdtvgVVKoDXX33qxriMaai`, `READY`).
  - Reverted experimental `triggers` key in `vercel.json` cleanly (verified `git diff cfc8cc1 --stat` returned zero code/config differences) prior to adding this final report.

### Vercel Deployments (`prj_RGTLpHALmgx5gLBEyUWA6iNxnqgv`)
| Environment | Deployment ID | State | URL / Alias | Notes |
|---|---|---|---|---|
| **Production (Untouched)** | `dpl_J6QE4gYF1KtfRV8C63ckEYXZChZs` | `READY` | `https://cloudpulse-staging.vercel.app` (`cloudpulse-staging-nyvl7g0q9-abpff.vercel.app`) | Pinned on `main` @ `2b5e5c7`; **not modified or promoted** |
| **Preview (Primary Verified)** | `dpl_HK29iRKqjWdJ6mHw3LyEBRMhWCco` | `READY` | `https://cloudpulse-staging-oz3tp4nb3-abpff.vercel.app` / `https://cloudpulse-staging-git-stage-11-serverless-compat-abpff.vercel.app` | Built `frontend` (`Next.js`) + `backend` (`FastAPI` 317.0 MB Large Function Beta); full API + UI verified |
| **Preview (Queue Trigger Check)** | `dpl_Hh99MYQdtvgVVKoDXX33qxriMaai` | `READY` | `https://cloudpulse-staging-qlomgf0g1-abpff.vercel.app` | Confirmed `framework: "fastapi"` compiles `/fastapi` only (`All (1)`) |

---

## 5. Environment Configuration Summary (Secrets Redacted)

All staging secrets and infrastructure credentials were configured on `prj_RGTLpHALmgx5gLBEyUWA6iNxnqgv` strictly scoped to **`preview`** (except Blob Store auto-bound variables scoped to **`preview, development`**). Zero variables were modified or exposed in `production` or committed to Git.

| Variable | Scope | Storage Type | Configured Value / Redacted Summary |
|---|---|---|---|
| `ENVIRONMENT` | `preview` | Plain | `staging` |
| `LOG_LEVEL` | `preview` | Plain | `INFO` |
| `VERCEL_SUPPORT_LARGE_FUNCTIONS` | `preview` | Plain | `1` (enabled 317.0 MB Python bundle on Hobby) |
| `DATABASE_URL` | `preview` | Sensitive | `[REDACTED]` (`cloudpulse_app` @ Neon `-pooler` TLS endpoint, `NOBYPASSRLS`) |
| `MIGRATION_DATABASE_URL` | `preview` | Sensitive | `[REDACTED]` (`neondb_owner` direct non-pooled TLS endpoint; distinct from runtime) |
| `DB_USE_NULL_POOL` | `preview` | Plain | `true` |
| `RUN_MIGRATIONS_ON_STARTUP` | `preview` | Plain | `false` |
| `REDIS_URL` | `preview` | Sensitive | `[REDACTED]` (Upstash `rediss://`, `TLSv1.3`, port 6379) |
| `JOB_RUNNER_MODE` | `preview` | Plain | `vercel_queue` |
| `VERCEL_QUEUE_TOPIC` | `preview` | Plain | `billing-imports` |
| `VERCEL_QUEUE_MAX_ATTEMPTS` | `preview` | Plain | `3` |
| `VERCEL_QUEUE_RETRY_AFTER_SECONDS` | `preview` | Plain | `30` |
| `STALE_INGESTION_JOB_MINUTES` | `preview` | Plain | `15` |
| `CRON_SECRET` | `preview` | Sensitive | `[REDACTED]` (64-char random hex) |
| `STORAGE_BACKEND` | `preview` | Plain | `vercel_blob` |
| `BLOB_ACCESS` | `preview` | Plain | `private` |
| `BLOB_READ_WRITE_TOKEN` | `preview, development` | Sensitive (Blob Store) | `[REDACTED]` (bound to `store_VXPQcCJyCRA1Cgz5`) |
| `BLOB_STORE_ID` | `preview, development` | Blob Store | `store_VXPQcCJyCRA1Cgz5` |
| `BLOB_WEBHOOK_PUBLIC_KEY` | `preview, development` | Sensitive (Blob Store) | `[REDACTED]` |
| `JWT_SECRET_KEY` | `preview` | Sensitive | `[REDACTED]` (64-char random hex) |
| `JWT_ALGORITHM` | `preview` | Plain | `HS256` |
| `MASTER_KEK_B64` | `preview` | Sensitive | `[REDACTED]` (32-byte base64 key) |
| `ENABLE_PUBLIC_DEMO` | `preview` | Plain | `true` |
| `TRUSTED_PROXY_HOPS` | `preview` | Plain | `1` |
| `CORS_ORIGINS` | `preview` | Plain | `["https://cloudpulse-staging.vercel.app","https://cloudpulse-staging-git-stage-11-serverless-compat-abpff.vercel.app"]` |
| `BACKEND_INTERNAL_URL` | Runtime Service Binding | System-managed | Bound by Vercel Services from `frontend` -> `backend` |

### Phase 5 Security Hardening Changes Included
- `backend/app/core/config.py`: Rejects `REPLACE_` placeholders, localhost/container hosts, owner/superuser DB usernames in runtime `DATABASE_URL` (`neondb_owner`, `cloudpulse_owner`, `postgres`, `cloud_admin`, `neon_superuser`, or matching `MIGRATION_DATABASE_URL`), non-`rediss://` or unauthenticated Redis URLs, empty `CORS_ORIGINS`, and non-`https://` `CORS_ORIGINS` across both `staging` and `production`.
- `backend/app/core/logging.py`: Added DSN/secret keys (`database_url`, `migration_database_url`, `redis_url`, `dsn`, `connection_string`, `blob_read_write_token`, `cron_secret`, `internal_cron_secret`) to `REDACTED_KEYS` and regex scrubbing for inline `://user:password@` URIs.
- `backend/app/modules/health/router.py`: Added `/api/v1/health` and `/api/v1/health/ready` routes alongside `/health` and `/ready`.
- `frontend/src/lib/bff-auth.ts` & `frontend/src/app/api/bff/[...path]/route.ts`: Prevents silent fallback to `http://localhost:8000` when `VERCEL === "1"`, returning clean `503 BACKEND_UNCONFIGURED` / `503 UPSTREAM_UNAVAILABLE` JSON responses.

---

## 6. Database and Redis Connectivity Results

### Neon PostgreSQL Data Parity & Live Connectivity
Verified directly via live Preview `/api/v1/health/ready` (`"postgres":"ok"`) and Neon `run_sql` read-only audit after all tests:
- **Alembic Revision:** `20261215_0008`
- **Organizations:** `27` (unchanged)
- **Users:** `24` (unchanged)
- **Canonical Cost Records:** `967` (`SUM(billed)=85318.100000`, `SUM(effective)=82146.600000`, unchanged)
- **FORCE RLS Tables (`relkind IN ('r','p')`):** `19` (`17` regular + `2` partitioned, unchanged)
- **Indexes / Constraints / FKs:** `714` / `749` / `557` (from verified Phase 3 restore audit)
- **Database Size:** `26 MB`
- **Backup Checksum:** `9152649db6ea1e51c2b6d3a87301aaf62237c581a86042c3ce5d35b662820856` (re-verified locally via `shasum -a 256`)

### Upstash Redis TLS & Revocation Verification
- **Live Preview Readiness:** `GET /api/v1/health/ready` -> `200 OK`, `{"status":"ready","checks":{"postgres":"ok","redis":"ok","storage":"ok"}}`.
- **Token Revocation Proof:** Issuing a demo JWT via `POST /api/v1/demo/session`, calling `POST /api/v1/auth/logout` (`204`), and replaying the same bearer token to `GET /api/v1/analytics/summary` returned **`401 UNAUTHORIZED`** (`"Access token has been revoked"`), confirming live JTI revocation storage in Upstash over TLS `rediss://`.
- **Resilience Suite (`tests/test_auth_redis_resilience.py`):** Passed in Phase 4 and within the 64-test backend `pytest` suite.

---

## 7. Test Results

### Live Preview Backend & BFF Verification (`dpl_HK29iRKqjWdJ6mHw3LyEBRMhWCco`)
| Check | Endpoint / Flow | Observed Result |
|---|---|---|
| Health & Readiness | `GET /health`, `GET /ready`, `GET /api/v1/health`, `GET /api/v1/health/ready` | `200 OK`; `environment="staging"`; `checks={"postgres":"ok","redis":"ok","storage":"ok"}`; `Cache-Control: no-store` on `/api/v1/*`; security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`) present |
| Demo Catalog & Session | `GET /api/v1/demo/workspaces`, `POST /api/v1/demo/session` | `200 OK`; 3 synthetic workspaces (`startup-aws`, `enterprise-multicloud`, `ai-gpu-infra`) |
| Auth & Core FinOps APIs | `GET /auth/me`, `/organizations/current`, `/analytics/{summary,timeseries,breakdown,explain,records,export.csv}`, `/forecasting`, `/forecasting/vs-budget`, `/budgets`, `/optimization/recommendations`, `POST /optimization/simulate`, `/savings-ledger`, `/waste/recommendations`, `/anomalies`, `/ingestion/{jobs,freshness}` | All **`200 OK`** returning real restored Neon data (`startup-aws` summary `$6,111.10` billed / `$5,917.60` effective; CSV export `49,100` bytes) |
| Next.js BFF Binding & CSRF | `GET /api/bff/csrf` -> `POST /api/bff/v1/demo/session` (with `X-CSRF-Token`) -> `GET /api/bff/v1/analytics/summary` -> `POST /api/bff/v1/auth/logout` -> `GET /api/bff/v1/analytics/summary` | CSRF missing -> `403 CSRF_VALIDATION_FAILED`; BFF session + analytics via `BACKEND_INTERNAL_URL` -> **`200 OK`**; logout -> `204`; post-logout summary -> **`401 UNAUTHORIZED`** |
| Negative Security Controls | Unauthenticated & bad JWT `/api/v1/analytics/summary`, non-member `X-Organization-Id` (`s7-a Corp`), Demo write `POST /api/v1/budgets`, `GET /api/v1/internal/ingestion/reconcile-stale` (missing/wrong secret), `OPTIONS` CORS `http://localhost:3000` | Unauth/bad JWT -> **`401`**; cross-tenant non-member -> **`403 FORBIDDEN`**; demo write & demo presign -> **`403 FORBIDDEN`**; unauthorized cron -> **`403 FORBIDDEN`**; localhost CORS -> **`400`** with no `Access-Control-Allow-Origin` |

### Live Preview Frontend Browser E2E Verification (`Meridian Global Retail (Demo)`)
Verified in real Chromium browser against `https://cloudpulse-staging-git-stage-11-serverless-compat-abpff.vercel.app`:
- **Landing (`/`) & Login (`/login`) & Demo (`/demo`):** Rendered cleanly, launched `Meridian Global Retail (Demo)`.
- **Overview (`/overview`):** Displayed `$31,886.00` EffectiveCost (`$34,586.00` BilledCost), `315` normalized records, `1` anomaly (`2026-12-12`, MAD `Z=44.03`), PVM movement `+$318.00` (`6.5%`), provider split (`aws`, `azure`, `gcp`), and 3 rendered ECharts canvases. Provider filter `AWS` dynamically filtered to `$14,378.00` EffectiveCost (`135` records).
- **Cloud Explorer (`/explorer`):** Service attribution (`AmazonEC2` `$12,690.00` Effective / `$14,580.00` Billed) and dimension switch (`Group By -> Region`) verified cleanly.
- **Forecasting (`/forecasting`):** `AutoETS`, WAPE `3.72%`, MAE `$26.71`, P10/P50/P90 ECharts chart, and budget performance (`$10,062.00 / $19,500.00`, 51.6%) rendered cleanly.
- **Optimization Studio (`/optimization`):** `8` opportunities (`$7,196.80` non-overlapping monthly potential) and live **What-If Simulation** updated projected run-rate (`$15,966.96/mo`, `25.1291%` reduction, hash `a0b50bb043`) with ECharts rendering.
- **Waste (`/waste`), Savings Ledger (`/savings-ledger`), Imports (`/imports`), Settings (`/settings`):** All rendered cleanly with real Neon datasets (`$5,185.60/mo` identified / `$112.00` realized in ledger; read-only guards on `/imports` and `/settings`).
- **Logout & Route Guard:** `Exit Demo` issued `POST /api/bff/v1/auth/logout` (`204`) and redirected to `/login`; navigating back to `/overview` redirected cleanly to `/login`.
- **Console Errors & Localhost Requests:** **`0` console errors**, **`0` `localhost` / `127.0.0.1` requests**.

### Local Automated Test & Quality Suites
| Suite | Command | Result |
|---|---|---|
| Backend Lint | `docker compose exec -T backend ruff check app tests` | `All checks passed!` |
| Backend Format | `docker compose exec -T backend ruff format --check app tests` | `123 files already formatted` |
| Backend SAST | `docker compose exec -T backend bandit -r app -ll` | `No issues identified` (`16,495` LOC) |
| Backend Typecheck | `docker compose exec -T backend mypy app` | `Success: no issues found in 98 source files` |
| Backend Unit/Integration | `docker compose exec -T -e ENVIRONMENT=test backend pytest -q` | **`64 passed in 17.82s`** |
| Frontend Typecheck | `(cd frontend && npx tsc --noEmit)` | Exit `0` |
| Frontend Lint | `(cd frontend && npm run lint)` | Exit `0` |
| Frontend Prod Build | `(cd frontend && npm run build)` | Exit `0` (17 routes built) |
| Local Playwright E2E | `(cd e2e && npx playwright test)` | Initial cold-start run: `4 passed, 1 failed` (`stage8.spec.ts:262` cold-start timing race when clicking `Save & Continue to Size` before `/api/v1/organizations/current` populated `editOrgName`). Warm re-run: **`5 passed (8.4s)`** |

---

## 8. Security Verification

| Check | Outcome | Evidence |
|---|---|---|
| Dependency Audit (Python) | **PASS** | `pip-audit --skip-editable -s osv`: `No known vulnerabilities found` |
| Dependency Audit (Node) | **PASS** | `npm audit --omit=dev --audit-level=high`: `found 0 vulnerabilities` |
| Secret Scanning | **PASS** | `gitleaks detect --source .` and `gitleaks git`: `no leaks found` |
| SAST (`bandit`) | **PASS** | `0` Medium/High findings across 16,495 lines of Python |
| Tenant Isolation / RLS | **PASS** | `19` FORCE RLS tables; `cloudpulse_app` has `NOBYPASSRLS`; live non-member cross-tenant header rejected `403` |
| Auth & Revocation | **PASS** | Missing/invalid JWT `401`; logout revokes JTI in Upstash Redis fail-closed (`401` on replay) |
| CSRF & Cookie Security | **PASS** | `/api/bff/*` rejects mutating requests lacking `cp_csrf`/`X-CSRF-Token` (`403`) |
| CORS | **PASS** | HTTPS staging/preview origins allowed; `http://localhost:3000` rejected (`400`, no ACAO) |
| Runtime Log Hygiene | **PASS** | Checked `get_runtime_logs` for `dpl_HK29iRKqjWdJ6mHw3LyEBRMhWCco`: JSON logs only, zero DSNs/secrets leaked |

---

## 9. Queue, Cron, and Blob Verification

### Private Vercel Blob (`cloudpulse-staging-blob`)
- **Configuration:** Store `store_VXPQcCJyCRA1Cgz5`, `Private` access, region `iad1`, bound only to `Preview, Development`.
- **Runtime Verification:** Readiness checks hit `vxpqccjycra1cgz5.private.blob.vercel-storage.com` cleanly (`"storage":"ok"`); Vercel Usage counters recorded `Storage: 0 B / 1 GB`, `Simple Operations: 4/10k`, `Advanced Operations: 5/2k`, `Data Transfer: 30 B / 10 GB`.
- **Presign Security:** `/api/bff/v1/ingestion/blob-upload` enforces auth + CSRF (`401`/`403` verified in Playwright `stage11-blob-auth.spec.ts`); server-side S3 presign returns `501` under `vercel_blob` (and `403` in demo mode).

### Scheduled Maintenance Cron
- `0 2 * * *` -> `/api/v1/internal/ingestion/reconcile-stale` registered in Vercel `Deployment Summary -> Global -> Cron Jobs` (`At 02:00 AM`).
- Missing/invalid `CRON_SECRET` rejected fail-closed with `403 FORBIDDEN`.

### Vercel Queues (Empirical Limitation)
1. **Hobby Quota Visibility:** Team Usage shows Queues quota `0 / 1,000,000` Message Sends.
2. **Subscriber Deployment Tests:**
   - `[[tool.vercel.subscribers]]` in `backend/pyproject.toml` was ignored by Vercel Services `framework: "fastapi"` (`dpl_HK29iRKqjWdJ6mHw3LyEBRMhWCco`).
   - Top-level `"subscribers"` in `vercel.json` (`b094513`) was rejected by `POST /v13/deployments` with **`403 forbidden: "Subscribers are not enabled for this team."`**
   - `services.backend.functions["app/worker/vercel_subscriber.py"].triggers` (`queue/v2beta`, `dpl_Hh99MYQdtvgVVKoDXX33qxriMaai`) built `READY` but still compiled only `/fastapi` (`All (1)`) and left `Observability -> Queues` empty (`No data found`).
3. **Preserved Fallback:** Local Docker Compose ARQ worker (`cloudpulse-worker`) remains fully intact and verified end-to-end (`stage8.spec.ts` FOCUS CSV ingestion).

---

## 10. Known Limitations & Remaining Blockers

1. **Production Cutover Deferred:** `https://cloudpulse-staging.vercel.app` (`dpl_J6QE4gYF1KtfRV8C63ckEYXZChZs`) remains on `main` (`2b5e5c7`) per Stage 12 review gate. Once approved, promoting requires syncing `Preview` env vars + Blob connection scopes carefully if Production is moved to `stage-11-serverless-compat`.
2. **Vercel Queues Push Subscribers Unavailable in Current Hobby Services Setup:** Top-level `subscribers` returns `403` for this team, and `FastAPI` service mode builds only the web entrypoint. Asynchronous billing ingestion via `vercel_subscriber` cannot execute on Vercel Preview without an architectural bridge (e.g., Next.js Route Handler trigger forwarding via `BACKEND_INTERNAL_URL` with signed internal auth, if `queue/v2beta` triggers are enabled on Node routes) or a dedicated worker host.
3. **Neon Write-Path Frozen by Phase Policy:** Live Preview end-to-end tests used Explore Demo (`Meridian Global Retail` / `ApexPay Startup Cloud`) and negative write/auth assertions rather than mutating Neon tables via user registration or file import persistence.
4. **Onboarding Step 1 Cold-Start UI Race (Local Test Observation):** In local Playwright runs against freshly booted containers, clicking `Save & Continue to Size` on `/onboarding` before `GET /api/v1/organizations/current` resolves sends an empty `name` (`422`); warming or waiting for profile hydration resolves cleanly (`5/5` pass).

---

## 11. Cost Verification

| Platform | Verified Status | Current Cost |
|---|---|---|
| Vercel (`ABPFF` Hobby) | Active, `"No payment methods added"` | **\$0.00** |
| Neon (`cloudpulse-staging`) | Free Tier (`free_v3`), 26 MB stored | **\$0.00** |
| Upstash (`cloudpulse-staging`) | Free Tier (`noeviction`), no card | **\$0.00** |
| Private Vercel Blob | `0 B / 1 GB`, `4 / 10k` simple ops | **\$0.00** |
| **Total Monthly Recurring Cost** | **Zero-Cost Verified** | **\$0.00 / ₹0** |

---

## 12. Final Acceptance Criteria Checklist

- [x] **Frontend deployment is READY** (Preview `dpl_HK29iRKqjWdJ6mHw3LyEBRMhWCco`; Production `dpl_J6QE4gYF1KtfRV8C63ckEYXZChZs` untouched as instructed)
- [x] **Backend deployment is READY** (Preview `dpl_HK29iRKqjWdJ6mHw3LyEBRMhWCco`, `317.0 MB` Python Large Function Beta)
- [x] **Live frontend connects to deployed backend** (Verified via `/api/bff/*` + `BACKEND_INTERNAL_URL`)
- [x] **Backend connects to Neon PostgreSQL** (`"postgres":"ok"` on live Preview + real Neon query results)
- [x] **Backend connects to Upstash Redis over TLS** (`"redis":"ok"` + live JTI revocation verified)
- [x] **Authentication works** (Demo session, BFF cookies, CSRF, `401` on invalid/revoked/missing tokens)
- [x] **Tenant isolation passes** (`403 FORBIDDEN` on non-member org + `19` FORCE RLS tables + `NOBYPASSRLS`)
- [x] **Dashboard loads real data** (`/overview`, KPIs, PVM, 3 ECharts canvases)
- [x] **Analytics and forecasts work** (`/explorer`, `/forecasting`, `/budgets`)
- [x] **Optimization and savings modules work** (`/optimization` + What-If Simulation, `/waste`, `/savings-ledger`)
- [~] **Billing import works** (Readiness, freshness, job history, demo/CSRF guards, and local Docker ARQ ingestion `5/5` E2E verified; live Neon write mutation intentionally skipped per data-freeze condition)
- [x] **Reports and exports work** (`/api/v1/analytics/export.csv` `200 OK`, `49,100` bytes)
- [ ] **Queue processing works, if supported** (Not supported under current Hobby Services configuration: `403: Subscribers are not enabled for this team`; local ARQ preserved)
- [~] **Private Blob upload/download works, if supported** (`Private` store connected to Preview, live backend `storage: ok` check & BFF CSRF/auth route verified; mutating upload to Neon skipped per data-freeze condition)
- [x] **Security checks pass** (`ruff`, `bandit`, `mypy`, `pip-audit`, `npm audit`, `gitleaks`, CORS/CSRF/RLS)
- [x] **Existing data is preserved** (`27` orgs, `24` users, `967` records, Alembic `20261215_0008`)
- [x] **Railway resources remain untouched** (`Postgres` + `Redis` Online, 0 pending changes)
- [x] **Main branch remains unchanged** (`2b5e5c7d3af0313bd4d5b5f004d6b94717694bcb`)
- [x] **No payment card or paid billing has been activated**
- [x] **Total service cost remains \$0**
