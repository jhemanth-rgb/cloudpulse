# CLOUDPULSE

**Cloud Intelligence. Spend Smarter.**

CLOUDPULSE is an open, multi-cloud FinOps intelligence platform built on a provider-independent **FOCUS 1.2**-aligned canonical core (`OBSERVE -> EXPLAIN -> DECIDE -> SIMULATE -> VERIFY`).

> **Current Status:** Deployed and verified on **Vercel Hobby Preview** (`stage-11-serverless-compat`) using **Neon PostgreSQL Free**, **Upstash Redis Free (`rediss://`)**, and **Private Vercel Blob**, at **\$0.00 / ₹0** infrastructure cost. Production promotion (`main`) remains intentionally gated on explicit review.

---

## Architecture Overview

- **Frontend:** Next.js 16.5.1 (App Router), React, TypeScript, Tailwind CSS, Apache ECharts, Server-side BFF with HttpOnly cookies + Double-Submit CSRF protection
- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0 (Async), Alembic, Polars, DuckDB, StatsForecast
- **Database:** PostgreSQL 16 (`FORCE ROW LEVEL SECURITY` on 19 tenant-scoped tables + `NUMERIC(18, 6)` fixed-point precision + partitioned canonical fact table)
- **Redis & Revocation:** Redis (`rediss://` TLS 1.3 on Upstash Free), fail-closed JWT JTI revocation, atomic Lua rate limiting
- **Object Storage:** Private Vercel Blob (`vercel_blob`) in Preview/Serverless; MinIO (`s3`) in local Docker Compose
- **Background Processing:**
  - **Local / Containers (`JOB_RUNNER_MODE=arq`):** Dedicated ARQ + Redis worker (`cloudpulse-worker`)
  - **Vercel Hobby Serverless (`JOB_RUNNER_MODE=db_durable`):** PostgreSQL-backed durable state machine with atomic `claim_import_job_for_execution`, bounded retries, dead-letter tracking, manual `/jobs/{id}/retry`, and daily scheduled stale-job reconciliation (`0 2 * * *`)

---

## Documentation Index

| Document | Scope |
|---|---|
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | System topology, BFF/Service Bindings, FOCUS pipeline, RLS & Analytics data flow |
| [DEPLOYMENT.md](docs/DEPLOYMENT.md) | Local Docker Compose setup and Zero-Cost Vercel Hobby + Neon + Upstash + Blob deployment |
| [SECURITY.md](docs/SECURITY.md) | Auth/JWT/CSRF, Argon2id, RLS enforcement, KMS envelope encryption, CORS, & audit logs |
| [BACKGROUND_JOBS.md](docs/BACKGROUND_JOBS.md) | Comparison of ARQ, Vercel Queues (Hobby limitation), DB-durable execution, retries & recovery |
| [KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) | Free-tier quotas, Hobby platform constraints, and commercial SaaS prerequisites |
| [FINAL_READINESS_AUDIT.md](docs/FINAL_READINESS_AUDIT.md) | Complete Stage 13 readiness verdict across Staging, Security, Tests, and SaaS posture |

---

## Local Development Setup (Docker Compose)

```bash
cp .env.example .env
docker compose up -d --build
```

Services started:
- **Frontend (Next.js):** `http://localhost:3000`
- **Backend API (FastAPI):** `http://localhost:8000` (`/docs`, `/api/v1/health`, `/api/v1/health/ready`)
- **PostgreSQL 16:** `localhost:5432`
- **Redis 7:** `localhost:6379`
- **MinIO (S3):** `localhost:9000` (Console `localhost:9001`)
- **ARQ Worker:** `cloudpulse-worker`

Verify local stack health:
```bash
./scripts/verify_stack.sh
```

---

## Automated Verification Commands

```bash
# Backend lint, format, SAST, types, dependencies, and full pytest suite
docker compose exec -T backend ruff check app tests
docker compose exec -T backend ruff format --check app tests
docker compose exec -T backend bandit -r app -ll
docker compose exec -T backend mypy app
docker compose exec -T backend python -m pip_audit --skip-editable -s osv
docker compose exec -T -e ENVIRONMENT=test backend pytest -q

# Frontend checks
(cd frontend && npx tsc --noEmit && npm run lint && npm run build && npm audit --omit=dev --audit-level=high)

# Secret scan & Playwright E2E
gitleaks detect --source . --no-banner
(cd e2e && npx playwright test)
```
