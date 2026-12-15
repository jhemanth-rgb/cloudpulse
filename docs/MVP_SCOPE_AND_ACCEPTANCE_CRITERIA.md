# CLOUDPULSE — MVP Scope and Acceptance Criteria

**Document Status:** Stage 1 Discovery Deliverable  
**Access / Research Date:** 2026-12-10  
**Guiding Principle:** Ship a rock-solid, trustworthy, multi-cloud-capable `OBSERVE → EXPLAIN → DECIDE → SIMULATE → VERIFY` core first. Avoid building all 9 modules at full enterprise complexity simultaneously.

---

## 1. MVP Scoping Philosophy

1. **Single-Cloud & Multi-Cloud Ready From Day 1:** Organizations can start with **either** a single billing file upload, **one** cloud provider (AWS, Azure, or GCP), or **all three**—never forcing users to connect every cloud.
2. **Read-Only + Upload Dual Path:** Every core insight works from ingested billing exports (manual upload OR automated read-only connector). Where utilization telemetry (CloudWatch, Azure Monitor, GCP Monitoring) is absent, recommendations degrade gracefully to billing-only confidence tiers rather than failing or fabricating metrics.
3. **Progressive Complexity:** Startup onboarding takes < 10 minutes with sensible defaults; enterprise RBAC, Cost Centers, and Audit Logs exist underneath from Day 1 without cluttering initial screens.

---

## 2. Phased Release Plan

### Phase A: MVP (v1.0 — Public Demo & Production Foundation)

**In-Scope Modules & Capabilities:**
1. **Organization Settings (Core Onboarding & Security):**
   * Workspace creation, Auth + Backend RBAC (`Owner`, `Admin`, `Analyst`, `Viewer`).
   * **Billing File Uploader:** CSV / `.csv.gz` / Apache Parquet ingestion for AWS CUR 2.0 / FOCUS, Azure Cost Management exports, GCP BigQuery exports, and generic FOCUS 1.2 files.
   * **Read-Only Live Adapters (P0):**
     * AWS (S3 Data Exports Parquet + optional Cost Optimization Hub / CloudWatch read-only).
     * Microsoft Azure (Blob Storage Cost Exports + optional Cost Management Reader / Monitor).
     * Google Cloud (BigQuery Detailed / FOCUS export + optional Recommender / Monitoring).
   * Virtual Cost Center / Team mapping rules (tag, account/sub/project, service rules).
   * Audit log recording (auth, uploads, connector CRUD, role changes).
2. **Pulse Overview:**
   * `EffectiveCost` vs. `BilledCost` global toggle with explicit amortization status indicator.
   * MTD spend, projected month-end (P50 + P10–P90 band), active anomalies, top Cost Centers/Providers/Services.
   * **"What Changed" PVM Variance Card** (Usage Volume vs. Effective Rate vs. New/Removed Resources).
   * Data Freshness & Provider Parity Banner (showing last sync & any unamortized/missing-resource limits).
3. **Cloud Explorer:**
   * Multi-cloud & single-cloud slice-and-dice by Provider, Account/Sub/Project, Service Category, Service Name, Region, Charge Category, Cost Center, and Tags.
   * Time-series + breakdown tables + raw canonical line-item drilldown with `source_file_uri` / `source_row_ref` provenance.
   * Multi-currency display (native `BillingCurrency` + normalized org currency).
4. **Waste Intelligence (Core Evidence Engine):**
   * Deterministic billing + optional-telemetry detectors for: idle compute/DBs, unattached disks/IPs, old-gen storage tiers (`gp2 → gp3`), and unutilized commitments.
   * Evidence Cards showing historical cost, utilization metrics (if connected), explicit Confidence Tier (`High` / `Medium` / `Billing-Only`), and non-destructive remediation guidance.
5. **Cost Forecasting & Alerts/Budgets (Core):**
   * 30–90 day statistical forecast (AutoETS / Holt-Winters via `StatsForecast`) with P10/P50/P90 uncertainty bands and minimum-history guardrails (requires ≥ 14 days; warns on < 30 days).
   * Daily STL + MAD anomaly detection with Slack, Email, and Webhook alerts.
   * Simple monthly/quarterly budgets by Org, Provider, or Cost Center.
6. **Optimization Studio & Savings Ledger (MVP-Lite):**
   * **Optimization Studio (Lite):** Interactive scenario calculator to bundle selected open recommendations + simple commitment coverage % / growth % sliders and preview `EffectiveCost` & `BilledCost` impact.
   * **Savings Ledger (Lite):** Recommendation lifecycle state machine (`Open → In Progress → Implemented → Verified`) tracking 30-day post-action `EffectiveCost` vs. pre-action baseline with explicit confounding flags.

### Phase B: Release v1.1 (Enterprise Expansion & Deeper Simulation)
* **Executive Reports Module:** Automated scheduled PDF/CSV/JSON executive & board packs, multi-BU chargeback statements.
* **Advanced Optimization Studio:** Workload-level commitment curve optimization (1yr/3yr No-Upfront vs. Partial/All-Upfront SP/RI/CUD modeling).
* **Tier-2 Cloud Adapters:** Oracle Cloud Infrastructure (OCI), CoreWeave (AI/GPU FOCUS API), DigitalOcean.
* **Enterprise Identity:** SAML 2.0 / OIDC SSO, Scoped BU Viewer RBAC policies, Jira/ServiceNow bi-directional ticket sync.

### Phase C: Release v1.2+ (Cloud+ & Advanced Scale)
* **Tier-3 Providers & Cloud+:** Alibaba Cloud BSS OpenAPI, Snowflake/Databricks/OpenAI/Anthropic FOCUS 1.2+ ingestion.
* **Kubernetes Pod-Level Agent (Optional):** OpenCost/Prometheus ingestion for shared cluster pod/namespace splitting.
* **Opt-In Cross-Tenant Benchmark Priors:** Calibrating recommendation realization confidence from anonymized outcome history.

---

## 3. Explicit MVP Non-Goals (Out of Scope for v1.0)
* **Zero Automated Cloud Write/Delete Actions:** No AutoStopping proxies, no automated RI/SP purchasing, no Terraform PR bots.
* **No In-Cluster Kubernetes DaemonSets/Agents:** Shared cluster allocation in v1.0 relies on cloud tags/labels and billing-level node/cluster costs.
* **No Real-Time Sub-Minute Streaming:** Daily/tri-daily billing export cadence matches cloud provider billing settlement realities.
* **No Custom BI SQL Editor in UI:** Structured Explorer + CSV/JSON exports replace arbitrary user-written SQL in v1.0 (avoiding multi-tenant query security/performance risk).

---

## 4. MVP Acceptance Criteria (Testable Gates)

### Gate 1: Ingestion, Normalization & Financial Trust
1. **Multi-Format Upload:** Uploading a valid AWS CUR 2.0 Parquet, Azure Cost Export CSV, GCP BigQuery CSV/Parquet, or FOCUS 1.2 CSV completes asynchronously, handles gzip, rejects malformed/oversized payloads cleanly, and rejects duplicate SHA-256 uploads with an idempotent notice.
2. **Snapshot Overwrite Accuracy:** Re-importing an updated open-month AWS or Azure billing export replaces the prior open-month snapshot atomically without doubling spend totals.
3. **Billed vs. Effective Integrity:** Sum of `billed_cost` across any imported billing period matches the raw vendor export total within **±0.01%**. When an export lacks amortization data, CLOUDPULSE explicitly labels `EffectiveCost` as unamortized (`equals_billed_no_amortization_data`) rather than guessing.
4. **Raw Provenance:** Clicking any row in Cloud Explorer's line-item drawer reveals the `ingestion_batch_id`, `source_file_uri`, and `source_row_ref`.

### Gate 2: Single-Cloud & Multi-Cloud Parity
5. **Independent Provider Operation:** A workspace with only 1 uploaded CSV or only 1 connected provider (AWS OR Azure OR GCP) renders every MVP screen cleanly without empty broken widgets for unconnected clouds.
6. **Multi-Cloud Parity Disclosure:** A workspace combining AWS (hourly, amortized) and Azure MOSP (daily, unamortized) displays unified `ServiceCategory` charts *alongside* an explicit parity notice explaining granularity/amortization differences.

### Gate 3: Explainability, Forecasting & Anomaly Detection
7. **PVM Decomposition:** Any period-over-period change on Pulse Overview decomposes into `New Resources + Volume Delta + Rate/Discount Delta - Removed Resources = Total Delta` (mathematically summing to 100% of the change).
8. **Forecast Guardrails:** Time series with < 14 daily points disable statistical forecasting and display an informative "Insufficient History" state; ≥ 14 daily points render P10/P50/P90 intervals and historical MAPE/WAPE backtest metric.
9. **Anomaly Alerts:** Triggered anomalies display baseline expected band, deviation $, confidence score, and top ≤ 5 contributing `ServiceName`/`ResourceId` entries.

### Gate 4: Recommendations, Simulation & Verification
10. **Evidence Cards & Read-Only Safety:** Every Waste Intelligence item displays billing evidence, monitoring status (`Telemetry Verified` vs. `Billing-Only Heuristic`), and zero automated write actions.
11. **Scenario Simulation:** Adjusting commitment coverage or toggling recommendations in Optimization Studio Lite updates projected 30d/12m `EffectiveCost` and `BilledCost` within < 500ms without modifying production records.
12. **Savings Ledger:** Marking a recommendation `Implemented` creates a baseline snapshot and tracks subsequent 30-day spend on the target scope, explicitly displaying `Realized Savings`, `Realization %`, and any detected confounding flags (e.g., `Scope Volume Increased` or `Resource Terminated`).

### Gate 5: Security & Tenant Isolation
13. **Cross-Tenant Isolation:** Integration tests verify Organization A's JWT and DB session context (`app.current_tenant_id`) cannot read, filter, or infer Organization B's records across PostgreSQL RLS, Redis cache keys, and Object Storage signed URLs.
14. **RBAC Enforcement:** `Viewer` role receives HTTP `403 Forbidden` on connector mutations, upload deletion, and cost-center edits at the FastAPI backend regardless of UI state.
