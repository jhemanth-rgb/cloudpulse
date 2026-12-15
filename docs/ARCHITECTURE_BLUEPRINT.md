# CLOUDPULSE — Architecture Blueprint & Feasibility Evaluation

**Document Status:** Stage 1 Discovery Deliverable  
**Access / Research Date:** 2026-12-10  
**Scope:** Architecture evaluation, stack critique, data pipeline design, scaling path, and Architecture Decision Records (ADRs). *No code or infrastructure is created in Stage 1.*

---

## 1. Critical Evaluation of Proposed Technology Stack

| Layer | Proposed Choice | Evaluation Verdict | Rationale, Trade-Offs & Recommended Adjustments |
| :--- | :--- | :--- | :--- |
| **Frontend** | Next.js + TypeScript + Tailwind CSS + Framer Motion + Apache ECharts | **Approved (with guardrails)** | **Next.js + TS + Tailwind** offers strong SSR/App Router ergonomics and type safety. **Apache ECharts** is superior to lighter SVG libraries for dense multi-series financial charts, Canvas rendering performance at 10k+ points, built-in `AriaComponent`, and `decal` patterns ([Apache ECharts](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFxkaYVZvj4d-OdaKlQ23DiJRxw_jUTAUxkdAk3KnJpT1Qf1KmkZX0oPyaEJUaSvzM86KLgw8BPBBjcKLfU_8BX_ffhwx9TuqrKTnitooKj2lW3r0_j5Bj31HBdzHkkMUrZSXmMhofJT5EoAMaRAJEv-Q==)). **Guardrail:** Restrict **Framer Motion** to subtle layout/panel transitions; never animate large chart series re-renders or table rows where latency matters. |
| **Backend** | Python + FastAPI + Pydantic | **Approved** | Ideal fit: unifies the REST API layer with Python's analytical ecosystem (Polars, DuckDB, `StatsForecast`, cloud SDKs like `boto3`, `azure-storage-blob`, `google-cloud-bigquery`). Pydantic v2 ensures strict schema contracts between adapters, canonical models, and API responses. |
| **Processing** | Polars or Pandas + Background Workers + Statistical Forecasting | **Polars + DuckDB (Reject Pandas)** | **Reject Pandas** for billing Parquet/CSV pipelines: eager, single-threaded execution consumes 3–5x file size in RAM and risks OOM kills in containerized workers ([Uvik](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHGkX8dYP08JNUGwwGyYL0RaDwpzJdWdffoeC4BRckgLVfydGtpo2ahonKButgqvfJDg1kJtNPcE6bo7-tZYbDB_yCBYPRvVADZTmHKf8pftpV4RbQ1bLotkpD_zJc=)). **Adopt Polars (LazyFrame)** for typed adapter ETL/normalization + **DuckDB** optionally for out-of-core SQL scanning of massive raw Parquet archives. Use **Nixtla `StatsForecast`** (AutoETS, Holt-Winters, AutoARIMA) + `statsmodels` STL/MAD over heavy deep-learning models for fast, explainable, millisecond-per-series multi-tenant forecasting ([Nixtla](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHPsvbgZpJYr9Ps-kwqtw8ToawhJLjPMfKReVRtmYXZCnrfMSL3qHyipECzrbYuNPDx2J5yqFxm0Tv4YBnWR8RGh3kczfZkP5jiNiGhxDDui8YcgwIFYQpzAY-dseHOOdQLU4jBqwSw9HC6YP-PE81X0JHbjghRbPQWiVjOeT4=)). |
| **Data Tier** | PostgreSQL + Redis + Object Storage (S3/R2) | **Approved (with Partitioning + Rollup Strategy)** | **Object Storage** stores immutable raw uploaded/synced billing files + pre-converted Parquet archives. **PostgreSQL** (monthly range-partitioned on `charge_period_start`, composite-indexed with leading `organization_id`, enforced by **Row-Level Security**) handles tenant metadata, RBAC, recommendation ledger, and daily/hourly cost rollups. **Critical Limitation:** Plain PostgreSQL slows down beyond ~100M–500M raw billing line items per cluster; mitigate via **daily pre-aggregated rollup tables** in Postgres + **Parquet/DuckDB on Object Storage** for rare line-item drilldowns, with a clean Stage 3 escape hatch to ClickHouse/TimescaleDB if scale demands. **Redis** serves query caching, rate limiting, and ARQ/Dramatiq worker queues. |
| **Deployment** | Vercel (Frontend) + Railway (or alternative) for Backend | **Conditional Approval (Watch Worker Memory & Predictable Cost)** | **Vercel** is strong for Next.js. For FastAPI + Workers + Postgres + Redis, **Railway** gives rapid DX and per-second billing (~$10/GB RAM, $20/vCPU/mo) ([Granite](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHmTJ4QBBAXMTUN-8YI3O2-Io-CIWEENFJJ78Ep827m1FoZ9dM7BXrYTCqGNnJRbx8TgyGOMc5GPiE5WGwIhAXc_p3CbQzMEmn353yZ9Z45cvAzgbm4OL0WshnokxtBR00Skslmt6i6OqOZ3Psau1WlLTTlagpVNtCyguC_510C-mY=)), while **Render** provides fixed-size predictable worker tiers and **Fly.io** provides micro-VM isolation ([Dev.to](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEpdD4jsi01_jUa4pedHxByAJPR9scrXwgqGXD5fdRd6bk6N6hgdq46lAn4TzPaiQohe1BfWD21sF1F8pZa4H2_ef2A4eiFZZkGQt1f-d6MMQiItiV0_AQV7msl6Q6wJD0Wvn1T95Wj55pWvuvlDxQTci6q5VIgQrRsoZAO787gKFm3PA8q-_w=)). **Risk:** Large Polars Parquet ingestion jobs running 24/7 on Railway RAM can drive variable costs or OOM on small containers; isolate ingestion workers with strict memory caps/streaming chunks and keep external managed S3/R2 + KMS-ready secrets. |

---

## 2. System Topology: Modular Monolith With Isolated Workers

For Stage 2–3 production release, CLOUDPULSE should be built as a **Modular Monolith** (single deployable Python codebase separated into strict domain modules) paired with **dedicated asynchronous worker processes**—**not** microservices.

```
[Next.js Web App (Vercel)]
        │ HTTPS / JWT / REST
        ▼
[FastAPI API Gateway & Domain Modules (Railway / Render)]
  ├── auth_rbac      (JWT, RBAC, Org/Workspace Scoping, Audit Trail)
  ├── ingestion      (Upload Presigned URLs, Sync Scheduler, Batch State)
  ├── adapters/      (Plugin Registry: aws, azure, gcp, focus_csv, [oci, coreweave])
  ├── normalization  (Polars LazyFrame -> Canonical FOCUS + Rollup Builder)
  ├── intelligence   (PVM Explainability, Waste Rules, Forecasting, STL+MAD Anomalies)
  ├── simulation     (What-If Calculator, Savings Ledger Counterfactual Engine)
  └── reporting      (Notifications: Slack/Webhook/Email, Exports)
        │
        ├──► [PostgreSQL (RLS + Partitioned Rollups & Metadata)]
        ├──► [Redis (ARQ/Dramatiq Broker, Rate Limiter, Query Cache)]
        └──► [Object Storage S3/R2 (Encrypted Raw Exports + Canonical Parquet)]
        ▲
[Async Ingestion & Analytics Workers (Separate Worker Containers)]
```

### Why Modular Monolith Over Microservices?
* **Zero distributed-transaction overhead:** Atomic period-snapshot swaps, recommendation state transitions, and audit logs execute in single PostgreSQL ACID transactions.
* **Shared Pydantic canonical contract:** Adapters, API routes, and analytical workers share exact schema definitions without gRPC/Protobuf drift.
* **Clean Future Split:** Because `adapters/` and `intelligence/` communicate via Redis queues and Object Storage URIs, heavy ingestion workers can scale horizontally or migrate to dedicated compute (e.g., AWS ECS/Batch) without rewriting core modules.

---

## 3. Core Technical Flows

### 3.1 Provider Adapter Plugin Boundary (Zero-Core-Change Extensibility)
Every cloud provider implements an abstract `BillingProviderAdapter` contract:
1. `validate_credentials(encrypted_config) -> HealthCheckResult` (verifies read-only permissions + scopes).
2. `discover_available_batches(cursor) -> list[SourceBatchDescriptor]` (lists S3 manifests, Azure manifest blobs, BigQuery partitions, or uploaded files).
3. `fetch_and_stage(batch, local_stream) -> RawArtifactRef` (streams raw files to encrypted CLOUDPULSE Object Storage).
4. `normalize_to_canonical(raw_artifact_ref) -> PolarsLazyFrame[CanonicalFocusRecord]` (maps provider fields to FOCUS 1.2 + stores extra fields in `provider_extensions` JSONB + preserves `source_row_ref`).
5. `fetch_utilization_evidence(resource_ids, window) -> list[UtilizationSnapshot]` *(optional capability; returns explicit `UNSUPPORTED` or `PERMISSION_MISSING` when unavailable).*
6. `get_capabilities() -> AdapterCapabilities` (declares `supports_effective_cost`, `granularity`, `supports_resource_ids`, `known_limitations`).

Adding OCI, CoreWeave, or Alibaba Cloud in Stage 3+ means adding one module under `adapters/<provider>/` and registering it in the adapter registry—**zero changes** to Explorer, Forecasting, Anomaly Detection, or Savings Ledger.

### 3.2 Asynchronous Ingestion & Normalization Pipeline
1. **Trigger:** User uploads file directly via pre-signed Object Storage URL (bypassing API server RAM) OR scheduled sync cron enqueues provider sync job in Redis.
2. **Idempotency & Virus/Format Check:** Worker computes SHA-256 hash, checks magic bytes/Parquet header, enforces strict decompression ratio & row limits (zip-bomb protection).
3. **Polars Streaming Normalization:** `pl.scan_parquet` / batched CSV reader applies projection & predicate pushdown, validates `BillingCurrency`, separates `billed_cost` vs. `effective_cost`, attaches `fx_rate_applied`, and writes partitioned Canonical Parquet to Object Storage.
4. **Atomic Rollup Upsert (PostgreSQL):** Within a transaction (`SET LOCAL app.current_tenant_id = :org_id`), worker replaces active daily/hourly aggregated rollups for `(organization_id, provider_connection_id, billing_period_start)` so re-exported open AWS/Azure months never double-count.
5. **Post-Ingestion Triggers:** Enqueues incremental Anomaly Detection (STL+MAD), Budget Threshold Checks, Waste Rule Evaluation, and Savings Ledger Verification windows.

### 3.3 Analytical Engines
* **Explainable Cost Movements (PVM):** Deterministic SQL/Polars comparison between Period $T$ and Baseline $T-1$ grouping by `(provider, service_name, sku_id, resource_id)`:
  * Resources only in $T$ $\rightarrow$ **New Resources**
  * Resources only in $T-1$ $\rightarrow$ **Removed Resources**
  * Continuing resources: $\Delta \text{Cost} = (\Delta Q \times P_{T-1}) + (\Delta P \times Q_T)$ decomposing **Volume Change** vs. **Effective Rate/Discount Change** (guaranteed to sum identically to total delta).
* **Anomaly Detection:** Run daily on `(organization_id, cost_center_or_service)` series using **STL decomposition** (Loess trend + weekly seasonality) followed by **Median Absolute Deviation (MAD)** over residuals—preventing one-off migrations from skewing standard deviation baselines for weeks ([AnalyticsVidhya / FinOps](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFVwkbu7cEO0t_rWI_LcOhZqERu_ciHgoXYg75YIaLvFeE1oWxD7QS7K8GO0m2vsaMDt7iypCsbzoT28Py_M9mYZSp11epu5nzDZyih5s6ZUQ7_PvWosEQH1-Cl_HwOnrFyr0c2CZ2w2rIobA00pE4RApyXOhDyHNbubPAflbyg-Qnx8nFPukUGJGsxWdcyQBA=)).
* **Statistical Forecasting:** `StatsForecast` (`AutoETS` + `SeasonalNaive` fallback for short history) producing P10/P50/P90 quantile intervals, evaluated with rolling backtest WAPE.
* **Scenario Simulation & Savings Verification:** Simulation runs deterministically in memory over the tenant's 30–90d usage rollup; Savings Ledger stores `baseline_daily_effective_cost` at recommendation implementation time and computes `realized_savings = sum(baseline - post_actual)` over a 30-day verification window, annotating confounding changes (`usage_quantity_delta > 20%` or `resource_count_changed`).

---

## 4. Database Design & Multi-Tenant Isolation

* **Pooled Schema + Strict PostgreSQL RLS:** Every tenant-owned table (`organizations`, `cloud_connections`, `ingestion_batches`, `cost_rollups_daily`, `cost_centers`, `recommendations`, `savings_ledger`, `budgets`, `anomalies`, `audit_logs`) includes `organization_id UUID NOT NULL` as the leading column in primary keys and composite indexes ([Now-Next / Postgres RLS](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQE64_5QFnUl296RzjAVuDCvVvV0RFlSn6UGTgE_Enc3zRpXnpxeukdfZ5NRTqvnwAcbIFHt9wPsP7emZwA3Ia0lRCoxPjYn3HpRu4BHl7B13anj4lJWMhtPHF_2C-W3mlM0g-v-8XZpmvqUzIsJBMhWyWMhC7uI7iMHDleApO6Ebg==)).
* **Forced RLS (`FORCE ROW LEVEL SECURITY`):** Non-superuser application role sets `SELECT set_config('app.current_tenant_id', :org_id, true)` inside every SQLAlchemy/PgBouncer transaction block (`SET LOCAL` safe under transaction pooling).
* **Declarative Range Partitioning:** `cost_rollups_daily` and `cost_records_hot` (e.g., 90-day hot line items) partitioned monthly by `charge_period_start`, allowing instant partition drops/archival to cold Parquet without vacuum storms.
* **Heavy Raw Line-Item Storage:** Full historical line items stay in tenant-prefixed Object Storage Parquet (`s3://cloudpulse-data/{org_id}/canonical/...`) queried on demand by DuckDB/Polars when a user inspects raw lineage—keeping PostgreSQL storage and RAM lean and affordable.

---

## 5. Architecture Decision Records (ADRs)

### ADR-001: Modular Monolith + Async Workers Over Microservices
* **Context:** Small initial engineering footprint serving both startups and enterprises.
* **Alternatives:** (A) Microservices per domain + Kafka; (B) Modular monolith + Redis worker queue.
* **Decision:** Choose **(B)**.
* **Rationale & Trade-offs:** Eliminates network serialization, distributed tracing complexity, and multi-repo CI/CD overhead in MVP while keeping domain boundaries decoupled enough to extract ingestion workers later.

### ADR-002: Polars + DuckDB Over Pandas for Billing Data Processing
* **Context:** CUR 2.0 and Azure Parquet exports can exceed hundreds of MBs to multi-GBs per billing period.
* **Alternatives:** (A) Pandas (`pyarrow`); (B) Polars LazyFrames + DuckDB; (C) Apache Spark cluster.
* **Decision:** Choose **(B)**.
* **Rationale & Trade-offs:** Pandas risks OOM crashes in container workers; Spark adds heavy JVM/cluster ops overhead for MVP scale. Polars/DuckDB deliver multi-threaded columnar pushdown in single Python worker containers; if single-tenant exports exceed >50GB/month at enterprise scale, Spark/ClickHouse can sit behind the same adapter boundary.

### ADR-003: Hybrid Storage — PostgreSQL Rollups + Object Storage Canonical Parquet
* **Context:** Storing billions of raw line items in hosted PostgreSQL is cost-prohibitive and slow for analytical scans.
* **Alternatives:** (A) All raw line items in Postgres; (B) ClickHouse/Snowflake from Day 1; (C) Postgres RLS for rollups/state + Object Storage Parquet (queried via DuckDB) for raw line-item lineage.
* **Decision:** Choose **(C)**.
* **Rationale & Trade-offs:** Keeps operational cost low for public demo and initial production (<$100–$250/mo infra baseline) while supporting <1.5s dashboard queries and lossless raw provenance. Trade-off: ad-hoc line-item lineage drilldowns have slightly higher cold-read latency (~1–3s via DuckDB/S3) than hot ClickHouse tables.

### ADR-004: Native FOCUS 1.2 Schema + `provider_extensions` JSONB
* **Context:** Multi-cloud schema drift across AWS, Azure, GCP, OCI, Alibaba, CoreWeave.
* **Alternatives:** (A) Custom proprietary schema; (B) Rigid FOCUS-only dropping extra fields; (C) Canonical FOCUS 1.2 + `provider_extensions` JSONB + adapter capability flags.
* **Decision:** Choose **(C)**.
* **Rationale & Trade-offs:** Leverages native provider FOCUS exports where available while preserving provider-specific operational metadata and explicitly surfacing missing amortization/granularity flags.

### ADR-005: Statistical Forecasting (`StatsForecast` + STL/MAD) Over Deep Learning / LLM Forecasting
* **Context:** Financial forecasting requires explainability, confidence intervals, and fast execution across thousands of tenant series.
* **Alternatives:** (A) Deep learning (TFT/LSTM) or LLM time-series; (B) `StatsForecast` (AutoETS/Holt-Winters) + STL/MAD.
* **Decision:** Choose **(B)**.
* **Rationale & Trade-offs:** Deterministic, zero-GPU cost, interpretable trend/seasonality components, calibrated P10/P50/P90 bands, and fast execution on CPU containers.

---

## 6. Deployment & Scaling Roadmap

* **MVP Infrastructure Footprint:**
  * Vercel (Next.js frontend, edge CDN).
  * Railway or Render: 1 FastAPI Web service, 1–2 Async Ingestion/Analytics Worker services (auto-scaled memory/concurrency), Managed PostgreSQL, Managed Redis, plus Cloudflare R2 / AWS S3 bucket (with SSE-KMS/SSE-S3 encryption).
* **Scaling Triggers:**
  * *Ingestion throughput bottleneck:* Scale worker container replicas horizontally via Redis queue depth; stream Parquet row-groups in chunks rather than loading whole files.
  * *Query latency > 1.5s on large enterprise tenants:* Add read replicas or introduce dedicated ClickHouse/DuckDB analytical cache per high-volume tier without changing API contracts.
