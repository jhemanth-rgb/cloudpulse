# CLOUDPULSE — Implementation Roadmap (Stage 3+ Execution Plan)

**Document Status:** Stage 2 Architecture & Engineering Blueprint  
**Date:** 2026-12-10  
**Sizing & Realism:** Structured for a focused, high-rigor solo/small-team engineering build prioritizing a demonstrable, production-oriented MVP and public demo before enterprise add-ons.

---

## Verified Delivery Status Snapshot (Updated 2026-12-15)
* **Stages 1–2 (Discovery, Architecture & Engineering Blueprint):** Complete (`docs/`).
* **Stage 3 (Foundation, Auth/RBAC, PostgreSQL RLS, Docker Stack):** Complete ([STAGE_3_COMPLETION_REPORT.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/STAGE_3_COMPLETION_REPORT.md)).
* **Stage 4 (Billing Ingestion Engine, FOCUS Normalization, MinIO & DuckDB):** Complete ([STAGE_4_COMPLETION_REPORT.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/STAGE_4_COMPLETION_REPORT.md)).
* **Stage 5 (Cost Intelligence PVM, MAD Anomalies, Waste Evidence Cards):** Complete ([STAGE_5_COMPLETION_REPORT.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/STAGE_5_COMPLETION_REPORT.md)).
* **Stage 6 (Cost Forecasting via StatsForecast, Backtesting, Budgets & Alerts):** Complete ([STAGE_6_COMPLETION_REPORT.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/STAGE_6_COMPLETION_REPORT.md)).
* **Stage 7 (Optimization Studio, Scenario Simulator & Counterfactual Savings Ledger):** Complete ([STAGE_7_COMPLETION_REPORT.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/STAGE_7_COMPLETION_REPORT.md)).
* **Stage 8 (Public Landing, Standard Auth & Onboarding, Isolated Explore Demo & Browser E2E):** Complete ([STAGE_8_COMPLETION_REPORT.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/STAGE_8_COMPLETION_REPORT.md)).
* **Stage 9 (Production Security, Reliability, CVE Remediation, Benchmarks & Release Hardening):** Complete — Verdict: `READY WITH DOCUMENTED LIMITATIONS` ([STAGE_9_COMPLETION_REPORT.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/STAGE_9_COMPLETION_REPORT.md), [DEPLOYMENT_RUNBOOK.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/DEPLOYMENT_RUNBOOK.md)).
* **Stage 10+ (Live Production Deployment on Vercel + Railway & Managed Cloud Rollout):** Pending user release approval.

---

## Phase 1: Foundation, Tenancy & Security Skeleton (Weeks 1–2)
**Objective:** Runnable Docker Compose stack, PostgreSQL RLS schema, Auth/RBAC, and CI quality gates.
* **Deliverables:**
  * Monorepo skeleton (`backend/`, `frontend/`, `docker-compose.yml`, GitHub Actions CI).
  * PostgreSQL 16 + Alembic migrations implementing all tables, monthly partitions, `cloudpulse_app` non-superuser role, and `FORCE ROW LEVEL SECURITY` policies from [DATABASE_SCHEMA.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/DATABASE_SCHEMA.md).
  * `StorageBackend` abstraction supporting MinIO (local Docker) and S3/R2 (production).
  * `auth` + `organizations` + `audit` modules: Argon2id auth, JWT/refresh rotation, RBAC permission guard, `audit_logs` writer.
  * Seed synthetic demo dataset generator (realistic 90-day multi-cloud AWS + Azure + GCP billing + sample utilization CSV/Parquet fixtures).
* **Exit Criteria:** RLS cross-tenant negative tests and RBAC `403` tests pass in CI against real Dockerized Postgres.

## Phase 2: Billing Ingestion Pipeline & Cloud Connectors (Weeks 3–4)
**Objective:** Complete `UPLOAD → VALIDATE → PARSE → NORMALIZE → DEDUPLICATE → STORE → AGGREGATE` pipeline + read-only connector contracts.
* **Deliverables:**
  * Presigned upload endpoints + ARQ Redis worker queue.
  * Validation layer (magic bytes, 25:1 zip-bomb guard, SHA-256 checksum deduplication).
  * Polars LazyFrame normalizers for FOCUS 1.0–1.2, AWS CUR 2.0, Azure Actual/Amortized, and GCP Detailed exports—preserving `provider_extensions` JSONB and separating `BilledCost` vs. `EffectiveCost`.
  * Atomic open-month snapshot replacement + `cost_daily_rollups` rebuild + DuckDB canonical Parquet archive write/query helper.
  * `BillingProviderAdapter` implementations for AWS, Azure, and GCP (envelope-encrypted credentials, live validation probe, paginated sync with backoff/caps, mocked & integration tested).
* **Exit Criteria:** Uploading `.csv`, `.csv.gz`, and `.parquet` fixtures passes `< 0.01%` reconciliation, open-month replacement drops stale snapshot totals cleanly, and `GET /analytics/records` traces any row to `raw_file_id` + `source_row_ref`.

## Phase 3: Intelligence, Simulation & Savings Ledger Engines (Weeks 5–6)
**Objective:** Power the `EXPLAIN → DECIDE → SIMULATE → VERIFY` workflow.
* **Deliverables:**
  * **Cost Intelligence Engine:** Deterministic PVM decomposition endpoint (`/analytics/explain`) + Cost Center virtual rule evaluator.
  * **Waste Intelligence Engine:** 5 core rules (`IDLE_COMPUTE`, `UNATTACHED_STORAGE`, `STORAGE_TIER_UPGRADE`, `NONPROD_24X7`, `COMMITMENT_GAP`) with Evidence Cards & confidence tiers.
  * **Forecasting & Anomalies:** Nixtla `StatsForecast` (`AutoETS` / `SeasonalNaive`, P10/P50/P90, `<14d` guard) + STL/MAD dual-gate anomaly detector + Budgets evaluator.
  * **Optimization Studio & Savings Ledger:** Interactive What-If simulation endpoint (`<300ms`) + recommendation lifecycle state machine + 30-day counterfactual Savings Ledger with confounding-factor flags.
* **Exit Criteria:** All mathematical invariant tests (PVM exact sum, forecast quantiles monotonic, confounding flag detection) pass 100%.

## Phase 4: Dark-Slate Next.js Frontend & E2E Verification (Weeks 7–8)
**Objective:** Accessible, responsive 8-page web application using Apache ECharts.
* **Deliverables:**
  * Global AppShell, dark-slate theme tokens, `CostBasisToggle` (`EffectiveCost` vs. `BilledCost`), `FreshnessParityPopover`, and accessible `<PulseChart />` (`Canvas` + `AriaComponent` + decal patterns).
  * All 8 core pages: `Login/Onboarding` (with 1-click Demo Dataset loader), `Pulse Overview`, `Cloud Explorer` (with Raw Lineage Drawer), `Waste Intelligence`, `Cost Forecasting` (Forecasts + Anomalies/Budgets tabs), `Optimization Studio`, `Savings Ledger`, and `Organization Settings`.
  * Playwright E2E suite + `@axe-core/playwright` WCAG 2.1 AA checks across desktop and mobile viewports.
* **Exit Criteria:** Full E2E `OBSERVE → EXPLAIN → DECIDE → SIMULATE → VERIFY` journey passes in CI with zero serious/critical accessibility violations.

## Phase 5: Public Demo Hardening & Deployment (Week 9)
**Objective:** Live recruiter-ready public demo & production deployment.
* **Deliverables:**
  * Read-only sandbox demo mode pre-loaded with realistic multi-cloud 90-day scenario data (so visitors explore immediately without signing up or sharing credentials).
  * Production deployment: Vercel (Next.js) + Railway/Render (FastAPI API + ARQ Worker + Managed Postgres + Managed Redis + Cloudflare R2/S3).
  * Security scan gate (`trivy`, `pip-audit`, `npm audit`, `bandit`, `gitleaks`), backup/restore verification drill, and README/Architecture showcase.
* **Exit Criteria:** Public URL live over HTTPS, demo workspace responsive `< 1.5s`, zero Critical/High vulnerabilities.

## Post-MVP Backlog (v1.1+)
* OCI, CoreWeave (AI/GPU FOCUS API), and DigitalOcean read-only adapters.
* Standalone `Executive Reports` scheduled PDF pack generator.
* SAML 2.0 / OIDC SSO and `scoped_bu_viewer` Cost-Center-scoped RLS policies.
* Jira/ServiceNow ticket sync and Slack/Email webhook dispatchers.
