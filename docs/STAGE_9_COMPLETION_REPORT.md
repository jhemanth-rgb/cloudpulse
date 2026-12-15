# CLOUDPULSE — Stage 9 Completion Report

**Stage:** Stage 9 — Production Security, Reliability & Release Hardening  
**Audit & Verification Date:** 2026-12-15  
**Deployment Readiness Verdict:** **`READY WITH DOCUMENTED LIMITATIONS`**  
**Production Deployment Status:** Not deployed (awaiting user approval & managed secret provisioning per Stage 9 rules).

---

## 1. Executive Summary

Stage 9 conducted a systematic adversarial security, multi-tenancy, Explore Demo isolation, dependency CVE, reliability, and performance audit across the full CLOUDPULSE stack (`backend/`, `frontend/`, `infrastructure/`, `scripts/`, `.github/workflows/`).

Every identified **High** and **Medium** application and dependency finding — including a cross-stage Pydantic `EvidenceSource` schema `500` on `GET /api/v1/waste/recommendations` exposed by the live API benchmark, an RBAC privilege-escalation vector in `add_member`, a hidden persistent write inside Demo `GET /api/v1/forecasting`, missing Redis rate limiters on auth and presign endpoints, absent production fail-fast secret checks, and `17` known Python/npm dependency vulnerabilities (`14` via `pip-audit`, `3` via `npm audit`) — was resolved and verified by automated tests, CVE scans, backup/restore drills, scale benchmarks, and headless Chromium E2E tests.

---

## 2. Security Audit Findings & Fixes Applied

| ID | Area | Severity (Pre-Fix) | Finding | Fix Applied & Verified | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **F-01** | RBAC / AuthZ | **High** | `update_member_role` guarded `owner` assignment, whereas `add_member` ([organizations/service.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/organizations/service.py)) allowed `admin` (`members:manage`) to pass `"owner"` or add `is_demo_user` principals (schema blocked `"owner"` on invite, but service lacked defense-in-depth and `is_demo_user` guard). | Added explicit `owner`-only and `not target_user.is_demo_user` checks in `add_member` & `update_member_role`; verified `422`/`403` in `test_stage9_security_hardening.py`. | **Resolved** |
| **F-02** | Production Config & Headers | **High** | [config.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/config.py) could silently boot in `staging`/`production` with dev JWT secret, dev KEK, MinIO dev creds, `localhost` URLs, or `*` CORS; `main.py` exposed `/docs` in production, wildcard CORS methods/headers, and lacked HTTP security headers; `next.config.ts` lacked edge security headers. | Added `@model_validator(mode="after")` failing fast on insecure secrets/URLs/storage in `staging`/`production`; restricted `jwt_algorithm: Literal["HS256"]`; disabled `/docs`, `/redoc`, `/openapi.json` in `production`; locked CORS methods/headers; added security headers in [main.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/main.py), [next.config.ts](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/next.config.ts), and [vercel.json](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/vercel.json). | **Resolved** |
| **F-03** | Auth & Upload Rate Limiting | **High** | Only `/demo/session` had Redis rate limiting; `/auth/register`, `/auth/login`, `/auth/refresh`, `/ingestion/uploads/presign`, and Demo `POST /optimization/simulate` lacked rate limiting. | Created atomic Lua Redis rate limiter in [rate_limit.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/rate_limit.py) enforcing `10/min` on auth IP + login email, `20/hr/org` on presign, and `30/min/IP` on demo simulations; verified HTTP `429 RATE_LIMITED` in tests. | **Resolved** |
| **F-04** | Explore Demo Isolation | **High** | `GET /api/v1/forecasting` fell through to `generate_forecast` (`INSERT` + `audit_logs` + `commit`) when requesting an unseeded scope under a Demo token; `/organizations` and `/auth/me` didn't explicitly re-filter memberships against `demo_list_workspaces()`. | Added stateless `_compute_stateless_forecast()` for Demo `GET /forecasting` (zero DB writes), blocked `generate_forecast` (`403`) for `tenant.is_demo`, filtered `/organizations` & `/me` memberships against `demo_list_workspaces()`, and added trailing-slash safety on `/optimization/simulate`. | **Resolved** |
| **F-05** | Dependency CVEs & Lockfile | **High** | `pip-audit` reported `14` CVEs (`cryptography 44.0.3`, `pyarrow 19.0.1`, `pytest 8.4.2`); `frontend/` lacked `package-lock.json` (breaking `npm ci` in CI) and `npm audit --omit=dev` reported `3` CVEs (`postcss <=8.5.22` high inside `next <16.3`, `echarts <6.1.0` moderate). | Upgraded backend deps (`cryptography>=50.0.0`, `pyarrow>=23.0.1`, `pytest>=9.0.3`, `pytest-asyncio>=1.0.0`, `pip-audit>=2.7.0`), upgraded frontend deps (`next@16.5.1`, `eslint-config-next@16.5.1`, `echarts@^6.1.0`), generated `frontend/package-lock.json`, updated `frontend/Dockerfile` to `npm ci`. Both `pip-audit` and `npm audit` now report `0` known vulnerabilities. | **Resolved** |
| **F-06** | Cross-Stage API Schema (`500`) | **High** | Live Stage 9 benchmark exposed HTTP `500` on `GET /api/v1/waste/recommendations`: Stage 7 optimization scans wrote `evidence_source='billing_supported'` to `optimization_recommendations`, rejected by Stage 5's `RecommendationOut` literal. | Extended `EvidenceSource` in [intelligence/schemas.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/intelligence/schemas.py), [types.ts](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/src/lib/types.ts), and [waste/page.tsx](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/src/app/waste/page.tsx); verified `200 OK` (`5.31 ms`) and Playwright Evidence Card rendering. | **Resolved** |
| **F-07** | Multi-Tenant Ingestion & Path Safety | **Medium** | `complete_upload` accepted `payload.connection_id` without confirming ownership within `tenant.organization_id` and could leave `queued` rows if Redis `enqueue_job` failed; `run_ingestion_job` joined `tmp / original_filename` without `sanitize_filename`. | Validated `connection_id` ownership (`403`), wrapped Redis enqueue failure (`status="failed"` + `503 QUEUE_UNAVAILABLE`), and applied `sanitize_filename(original_filename)` inside [pipeline.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/modules/ingestion/pipeline.py). | **Resolved** |
| **F-08** | Logging, CRLF & Error Leaks | **Medium** | Top-level-only log redaction could miss nested secrets; CRLF characters in strings or `X-Request-Id` weren't stripped; `RequestValidationError` echoed rejected `input` payloads. | Added recursive secret & CRLF sanitization in [logging.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/logging.py), sanitized `X-Request-Id` + enforced `2 MiB` JSON body cap (`413`) in [main.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/main.py), and stripped `input`/`ctx` from validation errors in [exceptions.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/exceptions.py). | **Resolved** |
| **F-09** | Redis Timeouts & Worker Shutdown | **Medium** | Shared Redis client lacked connect/read socket timeouts and used deprecated `.close()`; ARQ worker `on_shutdown` omitted `engine.dispose()` & Redis close. | Added 5s timeouts + `.aclose()` compatibility in [redis.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/core/redis.py) and clean disposal in [worker/main.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/app/worker/main.py). | **Resolved** |

---

## 3. Demo Isolation & Multi-Tenant Security Verification

Verified via [test_demo_isolation_and_security.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/tests/test_demo_isolation_and_security.py), [test_stage9_security_hardening.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/tests/test_stage9_security_hardening.py), [test_rls_tenant_isolation.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/tests/test_rls_tenant_isolation.py), [test_rbac_and_org_selection.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/backend/tests/test_rbac_and_org_selection.py), and Playwright E2E ([stage8.spec.ts](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/e2e/tests/stage8.spec.ts)):

- **PostgreSQL `ENABLE` & `FORCE ROW LEVEL SECURITY`:** Verified across `19` tenant-scoped tables/partitions reported during restore verification (`cloudpulse_app` role has `rolsuper = false`, `rolbypassrls = false`, `REVOKE UPDATE, DELETE ON audit_logs`).
- **`SECURITY DEFINER` Audit:** Only `auth_get_user_memberships(UUID)` and `demo_list_workspaces()` use `SECURITY DEFINER`, both pinned with `SET search_path = public, pg_temp` and explicit `GRANT EXECUTE TO cloudpulse_app`.
- **SQL Injection Audit:** All `text(...)` queries across `backend/app/` use static SQL with bound parameters (`bindparam(...)`), zero f-string SQL interpolation. DuckDB Parquet reads verify `orgs/{organization_id}/` prefix ownership and parameterize `read_parquet(?)`.
- **Demo Enforcement:** Demo JWTs expire in `30` minutes with `refresh_token=""`, cannot log in via `/auth/login`, cannot be refreshed, cannot be invited into customer orgs (`403`), cannot mutate records (`403`), execute `POST /optimization/simulate` and `GET /forecasting` cleanly without DB writes, and receive `403` on non-demo orgs.

---

## 4. Dependency & Security Scan Results

Executed inside `./scripts/verify_stack.sh` after the final code edit:

| Scanner / Gate | Command | Result |
| :--- | :--- | :--- |
| **Python Dependencies (OSV)** | `python -m pip_audit --skip-editable -s osv` | **`No known vulnerabilities found`** (`0` CVEs across runtime & dev packages) |
| **Frontend Prod Dependencies** | `npm audit --omit=dev --audit-level=high` | **`found 0 vulnerabilities`** |
| **Bandit SAST** | `bandit -r app -ll` | **`No issues identified.`** (`15,379` LOC scanned, `0` `#nosec` skips, `0` High/Medium) |
| **Ruff Lint & Format** | `ruff check app tests && ruff format --check app tests` | **`All checks passed!`** (`112 files already formatted`) |
| **Mypy Type Check** | `mypy app` | **`Success: no issues found in 94 source files`** |
| **Frontend Static Checks** | `npx tsc --noEmit && npm run lint && npm run build` | **`0` errors** (`Next.js 16.5.1 Turbopack`, `15/15` routes compiled) |
| **Trivy / Gitleaks (Local Host)** | `which trivy gitleaks` | **Not installed locally** (`gitleaks` configured in `.github/workflows/ci.yml`; documented below) |

---

## 5. Production Reliability, Deployment Prep & Backup/Restore Drill

### Created Deployment & Operations Artifacts (Not Deployed)
- [DEPLOYMENT_RUNBOOK.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/DEPLOYMENT_RUNBOOK.md)
- [.env.production.example](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/.env.production.example)
- [frontend/vercel.json](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/frontend/vercel.json)
- [infrastructure/railway/api.toml](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/infrastructure/railway/api.toml) & [infrastructure/railway/worker.toml](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/infrastructure/railway/worker.toml)
- [scripts/backup_and_restore.sh](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/scripts/backup_and_restore.sh)
- Updated [.github/workflows/ci.yml](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/.github/workflows/ci.yml) & [scripts/verify_stack.sh](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/scripts/verify_stack.sh)

### Live Backup & Restore Verification Output (`./scripts/backup_and_restore.sh`)
Executed non-destructively against running `cloudpulse-postgres` after seeding demo data (`demo_workspaces_ready count=3`):
- Created dump `/tmp/cloudpulse-backups/cloudpulse-20261215T095538Z.dump` (`857K`, SHA-256 `905c5d8a...`).
- Restored into isolated temporary database `cloudpulse_restore_verify`, verified integrity:
  - `organizations = 16`, `users = 13`, `canonical_cost_records = 945`, `force_rls_tables = 19`, `alembic_head = 20261210_0006`.
- Dropped temporary `cloudpulse_restore_verify` cleanly while preserving live data and Docker volumes untouched.

---

## 6. Performance & Scalability Benchmarks (Observed in Stage 9)

Executed inside `cloudpulse-backend` after final edits (zero fabricated timings):

### A. Live HTTP Endpoint Latency & Concurrency ([benchmark_stage9_e2e.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/scripts/benchmark_stage9_e2e.py))
| Workload | Observed Result |
| :--- | :--- |
| `GET /api/v1/analytics/summary` | `26.13 ms` |
| `GET /api/v1/analytics/explain` | `39.35 ms` |
| `GET /api/v1/analytics/breakdown?dimension=service_name` | `5.33 ms` |
| `GET /api/v1/waste/recommendations` | `5.31 ms` |
| `GET /api/v1/forecasting` | `7.68 ms` |
| `GET /api/v1/budgets` | `7.65 ms` |
| `GET /api/v1/optimization/recommendations` | `4.27 ms` |
| `GET /api/v1/savings-ledger` | `4.75 ms` |
| `POST /api/v1/optimization/simulate` | `13.64 ms` |
| `20` Concurrent `GET /api/v1/analytics/summary` | `100% 200 OK`, total `142.11 ms`, `p50 = 122.3 ms`, `p95 = 138.93 ms`, `max = 140.22 ms` |

### B. Large Billing Ingestion & Engine Benchmarks
- **Billing Ingestion ([benchmark_ingestion.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/scripts/benchmark_ingestion.py)):**
  - `1,000` rows (`208 KB`): `549.94 ms` e2e (`54.29 ms` DB insert), DuckDB Parquet query `228.14 ms`, `reconciliation_diff = 0.000000`.
  - `10,000` rows (`2.09 MB`): `3,986.78 ms` e2e (`502.77 ms` DB insert), `Postgres summary = 5.5 ms`, DuckDB `15.38 ms`, `reconciliation_diff = 0.000000`.
  - `50,000` rows (`10.49 MB`): `19,935.1 ms` e2e (`2,508.1 rows/s`, `2,467.72 ms` DB insert), `Postgres summary = 6.32 ms`, DuckDB `34.4 ms`, `peak_tracemalloc = 255.54 MB`, `peak_rss = 912.65 MB`, `reconciliation_diff = 0.000000`.
- **Cost Intelligence (`50,000` rows, [benchmark_stage5_intelligence.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/scripts/benchmark_stage5_intelligence.py)):**
  - PVM explain (`50k` rows): `101.73 ms` (`pvm_reconciliation_diff = 0.000000`); Resource attribution (`500` groups): `29.7 ms`; Seasonal MAD anomaly detection: `14.81 ms`; Waste evaluation (`500` profiles / `287` findings): `129.89 ms`.
- **Forecasting (`AutoETS`, [benchmark_stage6_forecasting.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/scripts/benchmark_stage6_forecasting.py)):**
  - `30d->30d`: `104.62 ms` (`WAPE = 3.0221%`); `90d->90d`: `139.87 ms` (`2.5583%`); `180d->180d`: `221.8 ms` (`1.5308%`); `365d->180d`: `356.51 ms` (`1.3013%`, `0.34 MB` tracemalloc).
- **Optimization & Simulation ([benchmark_stage7_optimization.py](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/scripts/benchmark_stage7_optimization.py)):**
  - `500` profiles (`914` recs): eval `198.96 ms`, sim `40.13 ms`; `2,500` profiles (`4,564` recs): eval `992.11 ms`, sim `189.42 ms`; `10,000` profiles (`18,251` recs): eval `4,351.75 ms`, sim `876.55 ms` (`28.05 MB` peak heap).

---

## 7. Final Regression & Browser E2E Verification Summary

- **Pytest (`docker compose exec -T -e ENVIRONMENT=test backend pytest -v`):** **`42 passed in 10.23s`** (`0` failed, `0` skipped, including Alembic `downgrade`/`upgrade` roundtrip and `test_stage9_security_hardening.py`).
- **Playwright Chromium E2E (`cd e2e && npx playwright test`):** **`4 passed (6.9s)`** (`0` failed, `0` skipped) covering `/`, `/demo` (all 3 workspaces + simulator + Waste Evidence Cards + `403` security), full Register -> Onboarding -> MinIO CSV Upload -> Overview -> Logout -> Login -> Expired Session flow, and responsive viewports (`1440×900`, `1280×800`, `768×1024`, `390×844`).
- **Docker Stack & Migrations:** All 6 services up (`postgres`, `redis`, `backend`, `frontend` healthy; `minio`, `worker` up); `alembic current` = `20261210_0006 (head)`.

---

## 8. Remaining Limitations & Readiness Verdict

1. **Pre-Provisioned Monthly Partition Horizon:** Monthly partitions currently span `2024_01` through `2027_12` (with `_default` catch-all partitions active); operations must add future monthly partitions prior to `2028-01` for optimal pruning.
2. **Container OS Image Scanning (`trivy` / `gitleaks`):** Neither `trivy` nor `gitleaks` is installed locally; container base OS image scanning should be run in GitHub Actions / registry prior to initial production cutover.
3. **Billing Export Ingestion vs. Live Cloud API Sync:** Read-only cloud connector credential encryption (`AES-256-GCM`) and metadata registration are implemented, while scheduled automated AWS/Azure/GCP billing API polling remains future scope beyond file uploads.
4. **Browser Token Transport:** Access/refresh tokens are stored in `localStorage` (`15m` access TTL, rotated opaque refresh tokens, CSP/XSS-safe headers, zero `innerHTML` sinks); switching refresh tokens to same-origin `HttpOnly; Secure; SameSite=Lax` cookies is recommended if the Next.js tier proxies auth endpoints in a future hardening pass.

### Final Verdict
**`READY WITH DOCUMENTED LIMITATIONS`** — Safe to proceed to production environment provisioning and staged rollout following [DEPLOYMENT_RUNBOOK.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/DEPLOYMENT_RUNBOOK.md) once user approves deployment.
