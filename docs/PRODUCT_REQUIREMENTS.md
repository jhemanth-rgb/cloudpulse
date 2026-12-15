# CLOUDPULSE — Product Requirements Document (PRD)

**Document Status:** Stage 1 Discovery Deliverable  
**Product Name:** CLOUDPULSE  
**Tagline:** *Cloud Intelligence. Spend Smarter.*  
**Access / Research Date:** 2026-12-10

---

## 1. Product Vision & Problem Statement

### Product Vision
Empower every organization—from a 5-person startup on one cloud account to a multi-business-unit global enterprise operating across multiple cloud providers—to understand cloud expenditure, trace the exact causes of cost movements, evaluate optimization trade-offs before acting, and verify realized savings with financial rigor.

### Problem Statement
Organizations face three compounding cloud financial management failures:
1. **Fragmented Visibility & Normalization Friction:** Cloud providers use incompatible schemas, account hierarchies, currencies, and amortization rules (`Billed` vs. `Effective`), forcing teams to choose between simplistic dashboards or costly manual ETL.
2. **Passive Reporting Without Decision Intelligence:** Existing dashboards report *what* changed weeks too late without mathematically decomposing *why* it changed, quantifying confidence behind optimization advice, or letting teams simulate scenarios prior to engineering execution.
3. **Unverified Savings Claims & Adoption Gaps:** Finance distrusts "potential savings" estimates that never materialize on invoices, while engineering rejects heavy enterprise FinOps tools lacking utilization evidence and modern UX.

---

## 2. Target Users, Personas & Jobs to Be Done (JTBD)

Target personas (detailed in [CUSTOMER_PERSONAS_AND_JOURNEYS.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/CUSTOMER_PERSONAS_AND_JOURNEYS.md)):
1. **Startup Founders / CTOs**
2. **Engineering Managers & Infrastructure Leads**
3. **FinOps Practitioners**
4. **Finance Managers (FP&A / Accounting)**
5. **Enterprise Cloud Administrators**
6. **Technology Executives (CIO / VP Engineering)**

### Core Jobs to Be Done
* **JTBD 1 (Startup/CTO):** *"When my cloud bill jumps unexpectedly, show me in under 5 minutes exactly which resources or usage changes caused it and what safe actions I can take without hiring a FinOps team."*
* **JTBD 2 (Engineering Manager):** *"Before I pull engineers off roadmap features to optimize infrastructure, prove to me with utilization metrics what we'll save, let me simulate the impact, and verify it actually worked afterward."*
* **JTBD 3 (FinOps Practitioner):** *"When unifying AWS, Azure, GCP, and future clouds, normalize costs cleanly into Billed vs. Effective views without losing provider nuance, and give me an auditable ledger of realized savings."*
* **JTBD 4 (Finance Manager):** *"At month-end close and quarterly planning, give me invoice-reconcilable BilledCost alongside amortized EffectiveCost, reliable forecasts with confidence bands, and clear variance explanations."*
* **JTBD 5 (Cloud Admin):** *"Let me connect multiple cloud environments using strictly read-only permissions (or test via file upload first), enforce organization-level isolation and RBAC, and audit every access."*

---

## 3. Product Objectives

1. **Universal Scalability:** Frictionless single-account/file-upload onboarding in < 10 minutes, scaling seamlessly to multi-cloud enterprise orgs with Cost Centers, RBAC, and audit logs.
2. **Provider-Independent Core:** Canonical FOCUS-aligned data model decoupled from cloud-specific ingestion adapters (AWS, Azure, GCP initial; OCI, CoreWeave, Alibaba extensible).
3. **Financial Trustworthiness:** Strict separation of `BilledCost` vs. `EffectiveCost`, deterministic decimal precision, raw record lineage, and transparent disclosure of missing/unamortized data.
4. **End-to-End Decision Loop:** Operationalize `OBSERVE → EXPLAIN → DECIDE → SIMULATE → VERIFY`.
5. **Zero-Risk Security Posture (v1):** Strictly **read-only** cloud integrations and manual billing uploads; zero automated cloud resource modification or deletion.

---

## 4. Functional Requirements

### FR-1: Ingestion & Provider Adapters
* **FR-1.1 Manual Billing File Upload:** Support drag-and-drop / API upload of CSV, gzipped CSV, and Apache Parquet billing exports (AWS CUR 2.0 / FOCUS, Azure Actual/Amortized/FOCUS, GCP BigQuery CSV/JSON/Parquet, or generic FOCUS 1.0–1.2 files) with automatic schema detection, checksum deduplication, and validation feedback.
* **FR-1.2 Direct Read-Only Cloud Integrations:**
  * AWS: Cross-account IAM Role (`ExternalId`) reading S3 Data Exports (CUR 2.0 / FOCUS Parquet) + optional read-only Cost Optimization Hub & CloudWatch utilization metrics.
  * Azure: Entra ID Service Principal (`Storage Blob Data Reader` + optional `Cost Management Reader` / `Reader`) ingesting Storage Cost Management Exports (FOCUS / Actual / Amortized) + Azure Advisor/Monitor metrics.
  * GCP: Service Account / Workload Identity (`bigquery.dataViewer`, `bigquery.jobUser`, optional `recommender` / `monitoring.viewer`) incrementally querying BigQuery Detailed/FOCUS billing exports.
* **FR-1.3 Adapter Extensibility:** New providers added by implementing a standardized Adapter Interface without altering core analytics, UI components, or DB schemas.
* **FR-1.4 Data Freshness & Parity Metadata:** Surface last-sync timestamp, billing period status (`Open` vs. `Closed`), missing-day gaps, and provider limitations (e.g., *"Azure MOSP lacks FOCUS amortization"*).

### FR-2: Canonical Normalization & Allocation
* **FR-2.1 Canonical Schema:** Normalize all ingested records to CLOUDPULSE's FOCUS 1.2-aligned schema (`BilledCost`, `EffectiveCost`, `ListCost`, `BillingCurrency`, `ChargePeriodStart`, `ServiceCategory`, `ChargeCategory`, `ResourceId`, `SubAccountId`, `Tags`, `provider_extensions`).
* **FR-2.2 Virtual Tagging & Cost Centers:** Allow users to map accounts, subscriptions, projects, services, and cloud tags into hierarchical **Cost Centers / Teams / Environments** without altering upstream cloud resources.
* **FR-2.3 Currency Normalization:** Store native `billing_currency` losslessly and support org-level reporting currency conversion with pinned historical FX rates.

### FR-3: Cost Exploration & Explainability
* **FR-3.1 Multi-Dimensional Slice & Dice:** Filter and group across providers, accounts/subscriptions/projects, services, regions, charge categories, tags, and cost centers with explicit `EffectiveCost` vs. `BilledCost` toggle.
* **FR-3.2 Explainable Cost Movements (PVM):** Decompose period-over-period cost changes into **New Resources**, **Usage Volume Change**, **Effective Rate / Discount Change**, and **Removed Resources**, ranked by absolute dollar contribution with linked `ResourceId`s.
* **FR-3.3 Raw Record Lineage:** Drill down from any aggregated chart bar/row to underlying canonical line items and source file/batch reference.

### FR-4: Anomaly Detection, Budgets & Forecasting
* **FR-4.1 Statistical Anomaly Detection:** Automated daily/hourly anomaly detection (STL + MAD baseline) surfacing severity, dollar deviation, expected range, and top contributing services/resources.
* **FR-4.2 Budgets & Alerts:** Configurable budgets by org, provider, or cost center with actual and forecast-breach thresholds routed via Email, Slack, or Webhooks.
* **FR-4.3 Cost Forecasting:** Statistical forecasts (30/90/180-day horizons) with confidence intervals (P10 / P50 / P90), model fit indicators, and manual growth/event adjustments.

### FR-5: Waste Intelligence, Scenario Simulation & Savings Ledger
* **FR-5.1 Evidence-Backed Recommendations:** Surface idle resources, unattached storage, outdated storage tiers (e.g., `gp2 → gp3`), rightsizing candidates, and commitment coverage opportunities with explicit **Evidence Cards** and confidence tiers (`High` when utilization metrics exist; `Medium/Low` heuristic when billing-only).
* **FR-5.2 Cost Scenario Simulation:** Interactive "What-If" modeling combining selected recommendations, commitment coverage %, and workload growth rates—projecting monthly/annual `EffectiveCost` and `BilledCost` deltas.
* **FR-5.3 Recommendation Lifecycle & Savings Ledger:** Track recommendations (`Open → In Progress → Implemented → Verified`) and measure post-implementation savings vs. pre-action counterfactual baselines, explicitly flagging confounding factors (e.g., traffic growth or resource deletion).

### FR-6: Governance, Reporting & Multi-Tenancy
* **FR-6.1 Progressive Organization Model:** Simple single-workspace setup for startups; multi-team Cost Centers, scoped RBAC (`Owner`, `Admin`, `FinOps Analyst`, `Finance Viewer`, `Engineering Viewer`, `Scoped BU Viewer`), and SSO readiness for enterprises.
* **FR-6.2 Executive Reports:** Scheduled or on-demand summary reports (PDF/CSV/JSON) covering spend, budget variance, multi-cloud breakdown, and Savings Ledger totals.
* **FR-6.3 Audit Logging:** Immutable audit log of auth events, role changes, connector updates, file uploads, and report exports.

---

## 5. Non-Functional Requirements

| Category | Target Requirement |
| :--- | :--- |
| **Security & Isolation** | Read-only cloud permissions only; PostgreSQL RLS + application-layer tenant scoping; AES-256/KMS encrypted connector credentials; TLS 1.2+ in transit. |
| **Financial Accuracy** | Exact fixed-point arithmetic (`NUMERIC(18,6)` / Python `Decimal`); zero silent coercion between `BilledCost` and `EffectiveCost`; reconciliation tolerance < 0.01% vs. raw source files. |
| **Performance** | Dashboard P95 query latency < 1.5s for up to 10M canonical rows/tenant via pre-aggregated rollups + Redis cache; async ingestion supporting 500MB–2GB Parquet/CSV files without blocking API workers. |
| **Reliability & Idempotency** | Atomic period-snapshot ingestion; duplicate file checksum rejection; retry with exponential backoff on provider APIs (respecting e.g. AWS 5 RPS / Azure 429 limits). |
| **Accessibility & UX** | Dark-themed UI compliant with WCAG 2.1 AA contrast ratios (≥ 4.5:1 text, ≥ 3:1 chart graphics), Apache ECharts ARIA + decal support, responsive desktop/tablet layouts. |
| **Extensibility** | Adapter plugin registry pattern; adding OCI or CoreWeave requires zero changes to core database analytics or UI views. |

---

## 6. Module Evaluation & Prioritization

| Module | User Problem Solved | Main Capabilities | Required Data | Dependencies | MVP Priority | Key Acceptance Criteria |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Pulse Overview** | Immediate visibility into total spend, burn trajectory & top changes | KPI cards (`Billed` & `Effective`), MTD vs. forecast, top cost drivers, PVM "What Changed", data freshness banner | Canonical cost records, forecasts, anomaly events | Ingestion + Normalization | **P0 (MVP)** | Renders single- or multi-cloud overview in < 1.5s; clearly flags data freshness & `Effective` vs `Billed` mode. |
| **2. Cloud Explorer** | Deep ad-hoc investigation & cost allocation across clouds/teams | Multi-dimensional grouping/filtering, Cost Center virtual rules, PVM drilldown, raw lineage view | Canonical cost records, virtual allocation rules | Normalization + Cost Center mapper | **P0 (MVP)** | Filters by provider, account/sub/project, service, tag, cost center; ties out to 0.01% of source export. |
| **3. Waste Intelligence** | Finding actionable waste with trustworthy engineering proof | Idle/orphaned/rightsizing/tiering findings, Evidence Cards (utilization + confidence badge), Jira/CSV export | Canonical costs + optional monitoring/advisor metrics | Explorer + Telemetry/Advisor adapters | **P0 (MVP — Core Rules)** | Separates High-confidence (telemetry-backed) vs. Billing-only findings; zero destructive actions. |
| **4. Cost Forecasting** | Predicting end-of-month & quarterly spend with uncertainty | Statistical forecasts (P10/P50/P90), STL+MAD anomaly baseline view, budget variance | Historical daily canonical cost time series (≥ 14–30d) | Normalization | **P0 (MVP — Baseline)** | Explicitly refuses/warns if < 14 days history; displays prediction intervals and historical backtest error. |
| **5. Alerts & Budgets** | Catching spikes & budget overruns early | Monthly/quarterly budgets, anomaly feed with root-cause summary, Slack/Email/Webhook alerts | Daily/hourly spend rollups, anomaly detector output | Forecasting + Notification worker | **P0 (MVP)** | Anomaly alert includes dollar delta, baseline range, and top 3 contributing resources/services. |
| **6. Optimization Studio** | Evaluating trade-offs before engineering or commitment spend | Interactive What-If simulation (rightsizing bundles, SP/CUD coverage %, growth multipliers), saved scenarios | Historical usage shapes, rate/list prices, open recommendations | Explorer + Waste Intelligence | **P1 (MVP-Lite / V1.1)** | Simulates `Billed` and `Effective` deltas without mutating cloud state; labels assumptions transparently. |
| **7. Savings Ledger** | Proving realized financial outcomes vs. claims | Recommendation state workflow, counterfactual baseline vs. post-action tracking, realization %, confounding flags | Canonical post-action cost series + recommendation metadata | Waste Intelligence + Optimization Studio | **P1 (MVP-Lite / V1.1)** | Tracks Open → Implemented → Verified; flags confounding volume shifts honestly. |
| **8. Executive Reports** | Monthly/QBR summaries for Finance & C-Suite | Scheduled/on-demand PDF/CSV/JSON packs, Billed vs. Effective reconciliation, BU accountability | Rollups, Budgets, Savings Ledger | Overview + Ledger + Budgets | **P1 (V1.1)** | Generates reproducible, timestamped report with currency & data-coverage disclosures. |
| **9. Organization Settings** | Secure onboarding, cloud connections, Cost Centers, RBAC & audits | Upload portal, Read-only AWS/Azure/GCP connectors, RBAC roles, Cost Center rules, Audit log viewer | Org metadata, encrypted credentials, audit logs | Auth/RBAC + KMS/Secrets | **P0 (MVP)** | Startup connects 1 cloud or uploads file in < 10 min; enterprise RBAC + audit logs enforced in backend. |

---

## 7. Success Metrics & Product Risks

### Success Metrics (Stage 2+ Targets — Hypotheses to Validate)
* **Onboarding Time:** < 5 minutes to first dashboard via file upload; < 15 minutes via read-only cloud role.
* **Financial Accuracy:** 100% deterministic reconciliation of `BilledCost` against source vendor invoices (< 0.01% rounding tolerance).
* **Engagement:** Weekly Active Engineering & Finance Users; > 30% of surfaced High-Confidence recommendations triaged within 30 days.
* **Verified Savings ROI:** Verified realized savings tracked in Savings Ledger exceeding subscription cost by ≥ 5x for paying customers.

### Product Risks & Constraints
1. **Cold-Start Data Quality:** New accounts or billing-only uploads without CloudWatch/Monitor metrics restrict rightsizing accuracy—mitigated by explicit confidence tiers.
2. **Backfill Gaps:** AWS Data Exports and GCP single-region BigQuery exports lack deep automatic history—mitigated by supporting immediate historical file upload alongside live connectors.
3. **Counterfactual Attribution Drift:** Post-implementation organic growth can mask realized savings—mitigated by transparent baseline comparison windows and confounding-factor flags.
4. **Scope Creep ("Cloud+ / SaaS / K8s Agents"):** Trying to ship Kubernetes eBPF agents, CI/CD PR bots, and SaaS connectors in MVP will delay core multi-cloud financial trust—defer K8s pod agents and automated actions to post-MVP releases.
