# CLOUDPULSE — Final System Architecture

**Document Status:** Stage 2 Architecture & Engineering Blueprint  
**Date:** 2026-12-10  
**Target Scope:** Production-oriented, realistic student-built MVP & public demo with clean scalability path.

---

## 1. Stage 1 Inspection & Conflict Resolution Log

Preserving all 12 Stage 1 research files untouched, the following cross-document inconsistencies identified during Stage 1 inspection are resolved here as binding Stage 2 engineering decisions:

| Decision ID | Conflict Observed in Stage 1 Docs | Binding Stage 2 Resolution |
| :--- | :--- | :--- |
| **RES-01** | RBAC roles differed across `PRODUCT_REQUIREMENTS.md` (6 roles), `MVP_SCOPE` (4 roles), and `SECURITY_AND_TRUST_MODEL.md` (5 MVP + 1 v1.1 roles). | Implement normalized `roles`, `permissions`, and `role_permissions` tables seeded with **4 MVP system roles** (`owner`, `admin`, `analyst`, `viewer`), keeping `scoped_bu_viewer` schema-ready for v1.1. |
| **RES-02** | `ARCHITECTURE_BLUEPRINT.md` placed 90-day hot records in Postgres + Parquet, whereas Stage 2 mandates `canonical_cost_records` in Postgres with monthly partitioning. | Keep **`canonical_cost_records`** (monthly range-partitioned, `NUMERIC(18,6)`, RLS-protected) AND **`cost_daily_rollups`** in PostgreSQL, while archiving normalized **Canonical Parquet** in Object Storage for DuckDB batch/cold analytics. |
| **RES-03** | Upload size bounds conflicted (`500MB–2GB` in PRD vs. `250MB/1GB` in Security Model). | Set realistic MVP defaults to **100 MB compressed / 500 MB uncompressed (max 5M rows/job)** for reliable single-worker execution on affordable hosting, configurable via env vars up to 250 MB / 1 GB. |
| **RES-04** | Navigation listed 9 modules (`Alerts & Budgets`, `Executive Reports`) vs. 8 required Stage 2 frontend pages. | Organize UI into the **8 core pages** (`Login/Onboarding`, `Pulse Overview`, `Cloud Explorer`, `Waste Intelligence`, `Cost Forecasting`, `Optimization Studio`, `Savings Ledger`, `Organization Settings`). Embed **Budgets & Anomaly Alerts** inside `Cost Forecasting` (Alerts/Budgets tab + Pulse Overview feed) and **Exportable Reports** inside `Pulse Overview` / `Savings Ledger` until v1.1 standalone `Executive Reports`. |
| **RES-05** | Equal weight on upload vs. live cloud connectors in early onboarding. | **Billing File Upload** (CSV, `.csv.gz`, Parquet) is the **primary zero-credential onboarding path**; AWS, Azure, and GCP read-only connectors are built behind the unified `BillingProviderAdapter` contract with full credential validation and scheduled/manual sync support. |

---

## 2. System Context & Topology

CLOUDPULSE uses a **Modular Monolith + Isolated Asynchronous Worker** architecture—avoiding microservices overhead while preserving strict module boundaries and horizontal worker scalability.

```mermaid
flowchart TB
    User["User Browser (Next.js App Router)"] -->|HTTPS / REST + JWT Cookie| Web["Vercel / Next.js 15 Frontend"]
    Web -->|HTTPS JSON + Presigned Upload Metadata| API["FastAPI Modular Monolith (Railway / Render)"]
    User -->|Direct Upload PUT (Prod) / Multipart Proxy (Local)| Obj["Object Storage Abstraction (MinIO / LocalFS / S3 / R2)"]

    subgraph BackendCore["FastAPI Application Core"]
        Auth["auth_rbac"]
        Ingest["ingestion"]
        Adapters["adapters (aws, azure, gcp, focus_upload)"]
        Norm["normalization (Polars)"]
        Intel["intelligence (PVM, Waste, StatsForecast, STL+MAD)"]
        Sim["simulation & savings_ledger"]
        Audit["audit & notifications"]
    end

    API --> BackendCore
    BackendCore -->|RLS Tx (SET LOCAL)| PG[("PostgreSQL 16 (Partitioned + RLS)")]
    BackendCore -->|Cache + Rate Limit + Queue| Redis[("Redis 7 (ARQ Queue + Cache)")]
    BackendCore -->|Read/Write Raw & Parquet| Obj

    Worker["Python ARQ Async Worker(s)"] -->|Dequeue Jobs| Redis
    Worker -->|Stream Raw & Write Canonical Parquet| Obj
    Worker -->|Polars ETL + DuckDB Queries| Duck["Embedded DuckDB / Polars"]
    Worker -->|Transactional Rollups & Ledger Updates| PG
```

---

## 3. Technology Stack Specification

### 3.1 Frontend
* **Framework:** Next.js (App Router, TypeScript strict mode).
* **Styling:** Tailwind CSS with custom dark-slate design tokens (`#0B0F14` canvas, `#111722` elevated cards, tabular monospace figures).
* **Visualization:** **Apache ECharts** (`echarts/core`, Canvas renderer, `AriaComponent` + decal patterns for WCAG 2.1 AA accessibility).
* **State & Data Fetching:** TanStack Query (cache invalidation, optimistic recommendation transitions, polling for async import jobs) + Zod runtime schema validation on API boundaries.

### 3.2 Backend (Modular Monolith)
* **Runtime & API:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2.0 (async `asyncpg` for API + sync/async for worker batch writes), Alembic for SQL migrations.
* **Module Layout (`backend/app/modules/`):**
  * `auth/`: JWT access/refresh tokens, password hashing (Argon2id), `organization_memberships`, RBAC dependency guards (`require_permission`).
  * `organizations/`: Org CRUD, settings, reporting currency, FX snapshots, Cost Centers & virtual mapping rules.
  * `connectors/`: Encrypted credential envelope storage, AWS/Azure/GCP read-only adapter registry, connection health checks.
  * `ingestion/`: Upload presigning, SHA-256 deduplication, job orchestration, schema detection, period-snapshot atomic swap.
  * `analytics/`: Cloud Explorer queries, PVM cost-movement decomposition, raw lineage lookup via DuckDB/Parquet or Postgres partitions.
  * `intelligence/`: Waste rule engine (billing + optional telemetry), `StatsForecast` forecasting (`AutoETS`), STL+MAD anomaly detector, budget evaluator.
  * `optimization/`: What-if scenario simulator (`SimulationScenario`) and `SavingsLedger` counterfactual engine.
  * `audit/`: Immutable append-only audit log writer & query API.

### 3.3 Data Engineering & Storage
* **Polars (LazyFrame):** Streaming/chunked parsing of CSV, `.csv.gz`, and Parquet exports with projection and predicate pushdown—strictly avoiding Pandas.
* **DuckDB:** Embedded analytical engine querying tenant-partitioned Canonical Parquet files on Object Storage for cold-history queries, complex multi-file joins, and raw-lineage verification without saturating Postgres RAM.
* **PostgreSQL 16:** System of record for tenants, RBAC, jobs, `canonical_cost_records` (monthly range-partitioned), `cost_daily_rollups` (monthly range-partitioned), budgets, forecasts, anomalies, recommendations, scenarios, savings ledger, and audit logs. Enforced via `FORCE ROW LEVEL SECURITY`.
* **Redis 7:** ARQ async worker broker, query-response cache (60–300s TTL keyed by `org_id` + `snapshot_version`), and sliding-window rate limiting.
* **Object Storage Abstraction (`StorageBackend`):**
  * `LocalFilesystemStorage` (optional ultra-light dev fallback) or `S3CompatibleStorage` (**MinIO** in local Docker Compose; **Cloudflare R2** or **AWS S3** in production).
  * Bucket layout:
    * `orgs/{org_id}/raw/{job_id}/{filename}` (immutable uploaded or synced raw billing file)
    * `orgs/{org_id}/canonical/provider={provider}/billing_period={YYYY-MM}/part-{job_id}.parquet`

---

## 4. Local Development & Production Deployment

### 4.1 Docker-Based Local Development
A single `docker-compose.yml` starts the entire environment with zero cloud dependencies:
* `postgres`: PostgreSQL 16 (initialized with non-superuser app role `cloudpulse_app` + migration bootstrap so RLS is tested locally identically to production).
* `redis`: Redis 7.
* `minio`: S3-compatible local Object Storage + auto-created `cloudpulse-billing` bucket.
* `api`: FastAPI hot-reload container.
* `worker`: ARQ async worker container executing Polars/DuckDB/StatsForecast jobs.
* `web`: Next.js dev server (or run natively on host for fast HMR).

### 4.2 Production Deployment Strategy
* **Frontend:** **Vercel** (zero-config Next.js SSR/Edge, preview deployments per PR).
* **Backend + Worker + Managed Data:** **Railway** or **Render** (2 Python containers from the same monorepo Dockerfile: `web` running `uvicorn`, `worker` running `arq`, plus Managed PostgreSQL, Managed Redis, and Cloudflare R2 / AWS S3).
* **Why this fits a student-built, recruiter-ready project:** Single monorepo (`frontend/`, `backend/`, `docs/`), reproducible `docker compose up`, zero Kubernetes/Kafka ops tax, yet genuine enterprise patterns (RLS, Polars, DuckDB, FOCUS 1.2, envelope encryption, async queues).

---

## 5. Key Architectural Trade-Offs

1. **PostgreSQL `canonical_cost_records` + `cost_daily_rollups` + Parquet Archive:** Keeping partitioned `canonical_cost_records` in Postgres satisfies relational provenance and immediate drilldowns for realistic MVP datasets (100k–10M rows), while pre-aggregated `cost_daily_rollups` keeps dashboard P95 < 500ms and Object Storage Parquet gives DuckDB an instant path to archive older months if Postgres storage grows.
2. **Modular Monolith vs. Microservices:** Single deployable backend codebase avoids network hops and distributed consistency bugs while allowing the `worker` process to scale RAM/CPU independently from the `api` process.
3. **Upload-First Onboarding vs. Live-Only Connectors:** Supporting zero-credential billing exports lets any recruiter, evaluator, or security-conscious buyer test the full `OBSERVE → EXPLAIN → DECIDE → SIMULATE → VERIFY` loop in 2 minutes using real or synthetic AWS/Azure/GCP/FOCUS files.
