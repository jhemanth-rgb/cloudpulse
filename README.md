# CLOUDPULSE

**Cloud Intelligence. Spend Smarter.**

CLOUDPULSE is a multi-cloud FinOps intelligence platform built on a provider-independent FOCUS-aligned core (`OBSERVE → EXPLAIN → DECIDE → SIMULATE → VERIFY`).

> **Project Status:** **Stage 3 (Repository Foundation & Core Infrastructure)** complete. Core database schema with PostgreSQL Row-Level Security (RLS), Argon2id/JWT auth + RBAC, ARQ/Redis worker foundation, Next.js dark-slate shell, Docker Compose, and CI pipelines are implemented. Billing ingestion, cloud adapters, and analytical intelligence engines follow in Stages 4–5 (see [IMPLEMENTATION_ROADMAP.md](docs/IMPLEMENTATION_ROADMAP.md)).

---

## Architecture Overview

* **Frontend:** Next.js (App Router), TypeScript, Tailwind CSS, Apache ECharts
* **Backend:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2.x (Async), Alembic
* **Async & Data:** Redis 7, ARQ Workers, PostgreSQL 16 (`FORCE ROW LEVEL SECURITY` + `SET LOCAL` tenant scoping)
* **Documentation:** Full Stage 1 Discovery & Stage 2 Engineering Blueprint inside [`docs/`](docs/)

---

## Local Development Setup (Docker Compose)

### 1. Prerequisites
* Docker & Docker Compose v2+
* (Optional for host-only tooling) Python 3.12+, Node.js 20+

### 2. Configure Environment
```bash
cp .env.example .env
```
Review `.env` and update secrets if running outside local development (never commit `.env`).

### 3. Start the Stack
```bash
docker compose up --build
```
Services started:
* **Frontend (Next.js):** http://localhost:3000
* **Backend API (FastAPI):** http://localhost:8000 (`/docs`, `/health`, `/ready`)
* **PostgreSQL 16:** `localhost:5432`
* **Redis 7:** `localhost:6379`
* **ARQ Worker:** background container connected to Redis & PostgreSQL

### 4. Apply Database Migrations
Migrations run automatically in the `backend` entrypoint on startup, or manually via:
```bash
docker compose exec backend alembic upgrade head
```

---

## Running Automated Tests Locally

### Backend Tests (inside Docker against real Postgres + Redis)
```bash
docker compose exec backend pytest -v
docker compose exec backend ruff check app tests
docker compose exec backend mypy app
docker compose exec backend bandit -r app
```

### Frontend Checks
```bash
docker compose exec frontend npm run lint
docker compose exec frontend npx tsc --noEmit
docker compose exec frontend npm run build
```

---

## Repository Layout

```text
CLOUDPULSE/
├── backend/            # FastAPI modular monolith, Alembic migrations, ARQ worker, pytest suite
├── frontend/           # Next.js App Router dark-slate UI, Tailwind, Apache ECharts shell
├── infrastructure/     # PostgreSQL role bootstrap & Docker support configs
├── scripts/            # Developer helper scripts (verify_stack.sh, etc.)
├── docs/               # Stage 1 Discovery, Stage 2 Architecture Blueprints & Stage Reports
├── .github/workflows/  # CI pipelines (pytest, ruff, bandit, mypy, tsc, eslint, docker, gitleaks)
├── docker-compose.yml
└── .env.example
```
