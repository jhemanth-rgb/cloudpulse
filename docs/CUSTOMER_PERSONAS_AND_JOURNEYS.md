# CLOUDPULSE — Customer Personas and User Journeys

**Document Status:** Stage 1 Discovery Deliverable  
**Access / Research Date:** 2026-12-10  
**Evidence Basis:** Desk research grounded in FinOps Foundation persona definitions, *State of FinOps* reports (2025–2026), and public practitioner documentation. No primary customer interviews have been conducted in Stage 1; all unvalidated behavioral expectations and willingness-to-pay ranges are explicitly tagged as **Assumptions** or **Open Interview Questions**.

---

## 1. Universal Customer Scalability Context

CLOUDPULSE is designed to serve organizations across four maturity stages without forcing smaller teams into enterprise ceremony or starving enterprises of governance:

1. **Early-Stage Startup:** Single cloud account (e.g., one AWS account or one GCP project), lean founding/engineering team, no dedicated FinOps role, founder or CTO owns spend visibility.
2. **Growing Business:** Multiple accounts, subscriptions, or projects across 1–2+ clouds, multiple product squads, shared Kubernetes/data platforms, emerging need for team-level showback and anomaly alerts.
3. **Mid-Sized Organization:** Multiple workloads, environments (prod/staging/dev), and cost centers; formal finance budgeting, commitment purchasing (RIs/Savings Plans/CUDs), and cross-team accountability.
4. **Large Enterprise:** Complex multi-cloud hierarchies (AWS Organizations, Azure EA/MCA, GCP Org/Folders), multiple business units, strict RBAC, GL/cost-center chargeback, procurement discount programs (EDP/MACC), and executive FinOps oversight.

---

## 2. Target Persona Research

### Persona 1: Startup Founders and CTOs

* **Primary Responsibilities (Desk Research):** Owning product delivery, architecture, burn rate/runway management, and early vendor/cloud decisions. Often acting simultaneously as lead architect, DevOps lead, and budget owner.
* **Cloud Spending Problems (Desk Research / Assumption):** Unexpected monthly invoice surprises caused by forgotten dev/test clusters, runaway NAT Gateway/egress charges, unthrottled AI/LLM API or GPU usage, or exhausting startup cloud credits without warning.
* **Existing Workflows (Desk Research):** Logging into native consoles (AWS Cost Explorer, GCP Billing Console, Azure Cost Management) only after receiving a billing alert or month-end credit card charge; ad-hoc spreadsheet checks.
* **Tools Currently Used (Desk Research):** Native cloud billing consoles, basic billing threshold emails, spreadsheets, and occasionally free tiers of developer-friendly FinOps tools (e.g., Vantage Starter or Harness Free Forever).
* **Information Needed:**
  * Current month-to-date spend vs. projected month-end bill and credit runway.
  * Immediate explanation of *what changed* when spend jumps day-over-day.
  * Safe, high-confidence, low-effort waste cleanup actions (e.g., unattached volumes, idle dev databases).
* **Decisions Made:** Whether to optimize vs. ship features, when to scale down non-production environments, whether to adopt commitment discounts (Savings Plans/CUDs) vs. preserve cash flexibility, and when to allocate budget to new AI workloads.
* **Frustrations and Unmet Needs (Desk Research & Assumption):**
  * Enterprise FinOps platforms are expensive, sales-gated, and take weeks of IAM/tag governance setup before delivering value.
  * Native consoles show *what* cost increased (e.g., "EC2-Other +$1,400") without explaining *why* in plain operational terms.
* **Barriers to Adopting a New Product (Assumption):**
  * Time-to-setup > 10 minutes.
  * Security anxiety around granting write permissions or overly broad IAM access to production accounts.
  * Unwillingness to pay high minimum monthly fees when monthly cloud spend is still $1k–$15k.
* **Expected Product Capabilities:** Fast read-only onboarding or instant CSV/Parquet billing upload, zero-tag-dependency visibility, plain-language cost movement explanations, anomaly alerts in Slack/email, and clear, risk-rated recommendations.
* **Potential Willingness to Pay (Assumption — Requires Validation):** Likely $0/month free tier at <$2.5k–$5k monthly cloud spend (matching market precedents such as Vantage Starter at $0 up to $2.5k/mo spend and Harness Free Forever under $250k/yr spend), scaling to $49–$200/month self-serve once cloud bills create material cash-flow risk.

---

### Persona 2: Engineering Managers and Infrastructure Leads

* **Primary Responsibilities (Desk Research):** Operating production and staging infrastructure reliability, balancing performance/SLAs against cost efficiency, managing Kubernetes clusters and CI/CD pipelines, and prioritizing engineering sprint capacity ([FinOps Foundation Personas](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQESX208SaMZxYQOOdU5ERoYiFpg44XcOr-jqYZqm-uzv60w_hKe7E2tuZxIddue9F5_OB8O6cmHy4MnTf_sZiI5xIB-OceKwBQmusdEFC_4xg0MJdYN2CAXPpQyIuUXqq0=)).
* **Cloud Spending Problems (Desk Research):**
  * Getting blamed for sudden cloud bill spikes weeks after a deployment occurred.
  * Receiving vague "cut cloud spend by 15%" mandates without resource-level proof that rightsizing will not degrade latency or uptime.
  * Shared multi-tenant services (Kubernetes clusters, RDS instances, NAT gateways, observability pipelines) obscuring which team or feature drove the increase.
* **Existing Workflows (Desk Research):** Exporting billing data or checking CloudWatch/Cloud Monitoring manually when Finance escalates a spike; digging through Terraform/CI logs to correlate infrastructure changes with billing dates.
* **Tools Currently Used (Desk Research):** CloudWatch, Azure Monitor, GCP Cloud Monitoring, Prometheus/Grafana, Kubernetes cost tools (Kubecost/OpenCost), native advisors (AWS Compute Optimizer, Azure Advisor, GCP Recommender), Slack, Jira.
* **Information Needed:**
  * Resource-level and tag/namespace-level cost attribution mapped to services and environments.
  * Causal attribution of cost movements (usage volume change vs. unit price/discount expiration vs. new resource deployment).
  * CPU/memory/IOPS utilization evidence alongside every rightsizing recommendation.
* **Decisions Made:** Which optimization tickets enter the next sprint, whether a spike is expected traffic growth or a bug/runaway job, and what instance family or autoscaling bounds to change.
* **Frustrations and Unmet Needs (Desk Research):**
  * Legacy FinOps tools present financial accounting jargon rather than engineering topology ([PlatformEngineering.org](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQENyRzZdAo-ZRHzjENkKEybyetvZZdMslcRjgh4WB6JAiyqsl-xARWSEkiinrDd_3Ml08ov-1-0BKPvcBbrweEQKrpc7oRabGQSLQhL5u-FWo6bwGCCgIH8o2L7UMpVfzgmekwIuYlGqDADWnIz0pbRNVeGurls0Kv6yEvQzSZduBljsS88E0zfjdmms4ccui4c0lO1kSM=)).
  * Recommendations often ignore burst patterns or memory peaks, eroding engineer trust after one bad resize.
  * No closed-loop proof that an optimization effort actually reduced the bill.
* **Barriers to Adopting a New Product (Assumption):** Alert fatigue from noisy anomaly detectors; skepticism of "black-box" AI recommendations without underlying metrics; fear of automated resource mutations breaking production.
* **Expected Product Capabilities:** Read-only posture initially; evidence-backed recommendations showing utilization & confidence levels; cost-change attribution down to `ResourceId`, `ServiceName`, and tags; "what-if" simulation before touching Terraform; verification of post-change savings.
* **Potential Willingness to Pay (Assumption — Requires Validation):** Typically influenced via CTO/VP Eng budget; strong preference for tools without per-seat penalties so the entire engineering org can inspect dashboards.

---

### Persona 3: FinOps Practitioners

* **Primary Responsibilities (Desk Research):** Bridging finance, engineering, and product teams; establishing FinOps culture; managing cost allocation, showback/chargeback, anomaly triage, commitment optimization, and KPI tracking ([FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQESX208SaMZxYQOOdU5ERoYiFpg44XcOr-jqYZqm-uzv60w_hKe7E2tuZxIddue9F5_OB8O6cmHy4MnTf_sZiI5xIB-OceKwBQmusdEFC_4xg0MJdYN2CAXPpQyIuUXqq0=); [State of FinOps](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHaXm8UWkrSxnWuljntA-VozjnR4w3D2oByxysQbi3dfNVjad5SLrvne2QkmTeJ9DW_UmaVtUcTE_0C6O15BenjPD-V6bPIBpqmMiS98sKG1Xv3i9NltPmTi3X1e0n8CIjxCNA8AXahKGR1xg==)).
* **Cloud Spending Problems (Desk Research):**
  * "Normalization tax" across AWS CUR, Azure Cost Management, and GCP BigQuery exports with incompatible schemas and cost definitions ([Amnic / FOCUS](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQH_gu76D2Dm5BfsPSlx-ZIUKvwa9ubK-RlSgnhBx5Sm_bgaL5pVn-U2hs06ppbBy2zBL9xDIyPXGdHVVrvm4YoRu4ooU-lQKABKXo9YddylgRTZDHnpbt6tf4DmpTfwKxbi1_DUDU6z6VfUBEAtIXrmcHpO_L9HCp9IxBtH7LOo)).
  * Tagging gaps and allocation drift across clouds ([OpsLyft](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFS8hW5mi48YTKQG8f1HD0QKPfEGH549L_ihh9ijM_IbNY-CS3NTHTcXSCDwRu7hShIG6hdpwe5Sulg2Ry85clUy0qwRrs07Z9OYTtOxqRJqEY-QgLQPXf9EmJ63AmZUu55fhkrhBqrVLD-sChhC__rbHz_QAM=)).
  * Diminishing easy optimization wins and difficulty proving ROI of cost prevention/recommendations ([nOps / State of FinOps](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHQOB6mO6rpLofXkPDgAGMaL_lkVaxSm9nPyGH3hCs_gZYR4g3McCERR21LY0DjJOyOP_q46Zku3IduEElhQtNbTl2nvCh9zW0ZDiDaL6a0aeCA8oPmuRtTfquMSrbHHxTbpEQ=)).
  * Rapid expansion into "Cloud+" (AI/GPU, SaaS, licensing) before tooling catches up ([State of FinOps 2025/2026](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFfNDLhfr4j1PqLsWHkLup_uqHIxiMBYVpV_xp_PtCTINotpE8ALpjsVzhxJBJCJvMA_M3DYIwyb-YREYLfNxx0gM2gtBNoxHCmlsYsXgoY68b7dz4aUZ-WQA4=)).
* **Existing Workflows (Desk Research):** Weekly anomaly reviews, monthly allocation/showback close, quarterly commitment (RI/SP/CUD) coverage reviews, maintaining custom SQL/dbt/spreadsheet normalization pipelines.
* **Tools Currently Used (Desk Research):** Cloudability, CloudHealth, CloudZero, Finout, Vantage, PowerBI/Looker/BigQuery/Athena, Jira, Slack.
* **Information Needed:**
  * Clean FOCUS-aligned separation of `BilledCost` (cash/invoice) vs. `EffectiveCost` (amortized).
  * Virtual allocation rules / cost-center mappings that survive inconsistent cloud tagging.
  * Auditable Savings Ledger reconciling *projected* vs. *verified realized* savings.
* **Decisions Made:** Which allocation rules to apply for shared costs, commitment sizing scenarios, which teams need enablement/escalation, and what FinOps KPIs to report to leadership.
* **Frustrations and Unmet Needs:** Spending more time reconciling data discrepancies across providers than driving actual optimization; inability to simulate commitment or architectural scenarios accurately; difficulty verifying whether engineers' completed tickets actually lowered effective spend vs. being masked by organic growth.
* **Barriers to Adopting a New Product:** Migration cost of rebuilding virtual tags/business mappings; distrust of tools that conflate `BilledCost` and `EffectiveCost` or hide missing provider data.
* **Expected Product Capabilities:** Native FOCUS foundation with preserved provider metadata, explicit data freshness & limitation indicators, scenario simulation, and recommendation-to-outcome verification ledger.
* **Potential Willingness to Pay (Desk Research & Assumption):** Mid-market to enterprise organizations already pay $2,000–$10,000+/month or 1%–3% of cloud spend for platforms like Cloudability/CloudHealth, though flat-fee predictability (like Finout) is increasingly preferred over percentage-of-spend penalties ([Finout](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEXXq_aDiq99Y5SWs3dpskoVfsqQz9K9CI8bQ2_MCuo-mf-5bIctIQkqHdLyfCNgquWONfyNE6UAbbSHGu3xB43q7vKeRwGprSxtSMZLYHX5_zA5Q==)).

---

### Persona 4: Finance Managers (FP&A & Cloud Accounting)

* **Primary Responsibilities (Desk Research):** Managing cloud budgets, monthly/quarterly forecasting, variance explanations, month-end close, CapEx vs. OpEx treatment, and invoice reconciliation ([Dotwork / FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQECfCcqbcsXpxWjJs3iHPLamRx086rN2q4mMPff55699BeXZFpHZzXHV3TELi6koXhRQVNzr-Tjf9VZbuI3FJzPsNI1-GStCTX12R43npXoZYU-zDFiVO3FC9CFNxJOdY5AsOyD7QT4ZnIJV3yHicHDy5Ci)).
* **Cloud Spending Problems (Desk Research):**
  * Huge cash spikes on upfront RI/Savings Plan purchase days distorting monthly P&L if unamortized (`BilledCost`), versus amortized views (`EffectiveCost`) not matching the cash invoice total.
  * Unpredictable variable cloud and AI spend causing budget-to-actual forecast misses.
  * Multi-currency invoicing (USD, EUR, etc.) and delayed billing adjustments/credits after month-end.
* **Existing Workflows (Desk Research):** Downloading PDF/CSV invoices from multiple cloud portals at month-end, building manual pivot tables in Excel/Google Sheets, emailing engineering leads to ask why a cost center jumped 22%.
* **Tools Currently Used (Desk Research):** Excel/Google Sheets, ERP systems (NetSuite, SAP), BI tools, cloud billing portals, Cloudability/CloudHealth in larger enterprises.
* **Information Needed:**
  * Both `BilledCost` (for invoice reconciliation) and `EffectiveCost` (for accrual/amortized unit economics).
  * Multi-month forecasts with confidence intervals (P10/P50/P90) and budget-vs-actual variance drivers.
  * Exportable, audit-ready executive/finance reports with clear currency and period boundaries.
* **Decisions Made:** Approving departmental cloud budgets, signing off on prepayment/commitment cash outlays, re-forecasting quarterly OPEX, and flagging cost center overruns.
* **Frustrations and Unmet Needs:** FinOps tools that show "engineering metrics" that don't tie out to the cloud provider invoice; lack of explainable variance summaries for board/CFO decks; inability to simulate how a 20% user growth or new commitment changes quarterly cash vs. accrual spend.
* **Barriers to Adopting a New Product (Assumption):** Unexplained numbers that cannot be reconciled to raw provider invoices; complex technical UIs requiring AWS/GCP nomenclature mastery; per-seat fees restricting finance-team read access.
* **Expected Product Capabilities:** Side-by-side Billed vs. Effective toggles, traceable raw-record provenance, budget variance alerts, statistical forecasts with uncertainty bands, and clean CSV/PDF/JSON executive reporting.
* **Potential Willingness to Pay (Assumption — Requires Validation):** High willingness to fund tools that demonstrably reduce forecast variance, cut month-end reconciliation hours, and verify hard-dollar savings for the P&L.

---

### Persona 5: Enterprise Cloud Administrators

* **Primary Responsibilities (Desk Research):** Managing cloud organization structure (AWS Organizations, Azure EA/MCA, GCP Organizations/Folders), IAM/RBAC, landing zones, billing export pipelines, tagging policies, and security compliance.
* **Cloud Spending Problems (Desk Research):**
  * Maintaining brittle custom ingestion scripts when cloud schemas change (e.g., legacy AWS CUR column drift or Azure EA vs. MCA structural differences).
  * Managing hundreds of accounts/subscriptions where teams have inconsistent permissions and incomplete tags.
  * Vendor security reviews rejecting FinOps tools that demand excessive IAM write privileges or store credentials insecurely.
* **Existing Workflows (Desk Research):** Deploying Terraform/CloudFormation/ARM templates to enable CUR 2.0, Azure Cost Management Exports, or GCP BigQuery exports; auditing IAM roles; troubleshooting missing billing partitions.
* **Tools Currently Used (Desk Research):** Terraform, AWS Organizations/Control Tower, Azure Portal/Bicep, GCP IAM/Resource Manager, SIEM/audit platforms.
* **Information Needed:**
  * Exact least-privilege read-only IAM/RBAC policies, trust relationships, and network egress requirements.
  * Ingestion pipeline health: last sync timestamp, missing partitions, schema validation errors, and provider coverage status.
  * Tenant-level RBAC and audit trails showing who accessed billing data, uploaded files, or exported reports.
* **Decisions Made:** Approving third-party tool security posture, provisioning cross-account read-only roles, scoping which accounts/subscriptions/projects map to which internal workspaces/cost centers.
* **Frustrations and Unmet Needs:** Third-party tools requesting `AdministratorAccess` or write access early in evaluation; opaque ingestion failures where dashboards silently show partial data; inability to isolate business-unit visibility inside one enterprise tenant.
* **Barriers to Adopting a New Product:** Any write permission requirement in MVP; lack of audit logs, encryption guarantees, or tenant isolation proof; poor documentation of provider-specific permissions.
* **Expected Product Capabilities:** Strictly read-only cloud connectors + manual billing upload option (for air-gapped or PoC evaluation), least-privilege IaC templates, explicit data freshness & gap indicators, RBAC, and immutable audit logs.
* **Potential Willingness to Pay (Assumption — Requires Validation):** Evaluates security/operational overhead rather than holding direct budget, acting as a mandatory **veto gatekeeper** in enterprise deals.

---

### Persona 6: Technology Executives (CIO, CTO, VP of Engineering, FinOps-Enabled Executive)

* **Primary Responsibilities (Desk Research):** Aligning technology investments with revenue and gross margin, overseeing multi-cloud and AI strategy, negotiating enterprise cloud contracts (EDPs/MACCs), and reporting technology ROI to the CEO/Board ([State of FinOps 2026](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQE4wlW647IaW4yPw-Q6pEyTN6PAZigtofvx_vlc6jObVDMisj7OuQiBtAIBMilpWLuUMYU_hVL0828K_vBl-ThGMm7CZho-FPT6gosTSTn5-H-ng8Hq-WTFFCfbNvqSml3MDrWaqWsKw263xRfW)).
* **Cloud Spending Problems (Desk Research):**
  * Funding surging AI/GPU initiatives by squeezing waste out of existing cloud workloads ("self-funding AI" mandate) ([FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFM8EtOTLtlR_tDCSyWQTEbp9a_WBV6TJKT9J1a4LVPxJFU7y6UiAvf6Op3KPSkU7iHuZ4X29VCyJTa3rLvf0O1--Tw8M6hBoSAiNp0eA==)).
  * Lack of apples-to-apples multi-cloud visibility across business units.
  * Skepticism when teams claim "$500k annualized savings" while the total cloud bill still climbs.
* **Existing Workflows (Desk Research):** Monthly or quarterly business reviews (QBRs) reviewing executive slide decks assembled manually by FinOps/Finance.
* **Tools Currently Used (Desk Research):** Executive summary reports, BI dashboards, enterprise FinOps executive scorecards.
* **Information Needed:**
  * High-level spend trajectory, forecast vs. budget, multi-cloud concentration, and business-unit accountability.
  * Verified realized savings (net of baselines and growth) in the Savings Ledger.
  * Scenario models comparing architectural shifts or commitment levels before signing multi-year cloud contracts.
* **Decisions Made:** Approving multi-year cloud commitments, reallocating engineering headcount toward optimization vs. new features, approving cloud migration or AI expansion budgets.
* **Frustrations and Unmet Needs:** Inflated "potential savings" numbers from tools that never materialize on invoices; difficulty understanding why spend increased across business units without sitting through a 45-minute technical deep dive.
* **Barriers to Adopting a New Product:** Cluttered engineering UIs that obscure executive KPIs; unverifiable ROI claims.
* **Expected Product Capabilities:** Executive overview ("Pulse Overview"), automated executive reports, verified Savings Ledger, and clean multi-cloud comparisons that clearly annotate provider-definition differences.
* **Potential Willingness to Pay (Assumption — Requires Validation):** Signs off on platform spend when ROI is proven via verified savings exceeding subscription fees by ≥5x–10x.

---

## 3. Realistic User Journeys

### Journey 1: Startup Using One Cloud Provider (Alex, Startup CTO on AWS)
* **Context:** 18-person Series A SaaS startup, 1 AWS account, $18,000/month spend, no dedicated FinOps engineer.
* **Trigger:** Monthly AWS bill jumped from $14,200 to $18,100 (+27%), and Alex wants to understand why before Monday's board update.
* **Step-by-Step Journey:**
  1. **Onboard (< 10 mins):** Alex signs up for CLOUDPULSE, selects *Startup Workspace*, and either uploads the latest AWS CUR 2.0 CSV/Parquet export or connects a read-only IAM Role (using CLOUDPULSE's least-privilege CloudFormation snippet).
  2. **Observe (`Pulse Overview`):** Within minutes, CLOUDPULSE displays MTD spend ($18,100), projected month-end spend ($19,400, P50), and flags an active anomaly on `AmazonEC2` / `NATGateway`.
  3. **Explain (`Pulse Overview` → `Cloud Explorer`):** Alex clicks *"Why did spend increase?"* CLOUDPULSE breaks down the +$3,900 delta into drivers: **+$2,350** from `DataTransfer-Out-Bytes` / NAT Gateway processing in `us-east-1` (started Nov 14), **+$1,100** from 3 newly launched `g5.xlarge` GPU instances tagged `env=ml-exp`, and **+$450** from organic RDS storage growth.
  4. **Decide & Simulate (`Waste Intelligence` → `Optimization Studio`):** Waste Intelligence surfaces two high-confidence findings backed by CloudWatch metrics: (a) 2 `ml-exp` GPU instances averaged <4% GPU/CPU utilization over 10 days, and (b) S3 VPC Gateway Endpoint missing on the staging VPC causing NAT data-processing fees. In Optimization Studio, Alex simulates shutting down idle `ml-exp` nodes nights/weekends and adding the S3 Gateway Endpoint—projecting **-$1,680/month** savings.
  5. **Act & Verify (`Savings Ledger`):** Alex's infra engineer applies the VPC endpoint and schedules the dev GPUs in Terraform (outside CLOUDPULSE, since CLOUDPULSE is read-only). Alex marks the recommendation *Implemented* in CLOUDPULSE with the implementation date. Over the next 14–30 days, the Savings Ledger compares actual post-action `EffectiveCost` against the baseline, verifying **$1,590/month realized savings (94.6% realization rate)**.

### Journey 2: Growing Company Using Multiple Cloud Providers (Priya, Infrastructure Lead at a 120-person Multi-Cloud SaaS)
* **Context:** Core SaaS runs on AWS ($65k/mo across 6 accounts), AI inference and analytics run on GCP ($32k/mo across 4 projects), and a newly acquired product runs on Azure ($18k/mo across 3 subscriptions).
* **Trigger:** Leadership wants a single monthly view of total cloud burn, and GCP Vertex AI / Compute Engine costs spiked 35% mid-sprint.
* **Step-by-Step Journey:**
  1. **Connect Multi-Cloud (`Organization Settings`):** Priya connects AWS Data Exports (CUR 2.0/FOCUS), GCP BigQuery Detailed Billing Export, and Azure Cost Management FOCUS Export—all using read-only credentials. Where Azure MOSP legacy billing exists on one sandbox subscription without FOCUS support, CLOUDPULSE ingests ActualCost CSV and flags the limitation transparently.
  2. **Unified Exploration (`Cloud Explorer`):** Priya groups spend by normalized `ServiceCategory` (Compute, AI/ML, Database, Storage) and normalized `SubAccount` across all three clouds. Currency is normalized using daily/period FX rates while preserving native `BillingCurrency` for audit.
  3. **Investigate & Allocate (`Cloud Explorer`):** Priya creates virtual allocation rules mapping `aws:env=prod` + `gcp:labels.team=ai-core` + `azure:sub=acq-prod` into unified Cost Centers (`Core Platform`, `AI Product`, `Acquired BU`), without waiting weeks for engineers to re-tag legacy resources.
  4. **Forecast & Alert (`Cost Forecasting` & `Alerts & Budgets`):** Priya sets a $120k total multi-cloud monthly budget with Slack anomaly alerts routed by Cost Center so the AI team receives GCP GPU alerts directly while Core Platform gets AWS RDS alerts.

### Journey 3: Enterprise With Multiple Accounts, Teams, and Business Units (Marcus, Enterprise FinOps Lead & Elena, Cloud Admin)
* **Context:** 2,500-employee fintech enterprise with 140 AWS accounts under AWS Organizations, 45 Azure subscriptions under MCA, and 60 GCP projects across 4 Business Units (Payments, Lending, Wealth, Platform Shared).
* **Trigger:** Preparing the quarterly FinOps review across BUs and evaluating an upcoming AWS Savings Plan renewal alongside Azure MACC draw-down.
* **Step-by-Step Journey:**
  1. **Governance & Isolation (`Organization Settings`):** Elena (Cloud Admin) configures SSO/RBAC so BU Leads can only view their assigned accounts/subscriptions, while Marcus (FinOps Lead) and Central Finance see enterprise-wide rollups. Audit logging records every connector change and report export.
  2. **Shared Cost Allocation (`Cloud Explorer`):** Marcus models proportional allocation rules for `Platform Shared` (Kubernetes control planes, transit gateways, security tooling) across the three revenue-generating BUs.
  3. **Scenario Simulation (`Optimization Studio`):** Ahead of procurement renewal, Marcus runs a 1-year Compute Savings Plan coverage simulation (60% vs. 75% vs. 85% coverage) showing projected `EffectiveCost` reduction, commitment break-even utilization, and cash (`BilledCost`) impact.
  4. **Executive Accountability (`Executive Reports` & `Savings Ledger`):** Marcus generates a QBR Executive Report showing each BU's budget variance, unallocated spend %, open vs. implemented recommendations, and verified realized savings across the enterprise.

### Journey 4: Finance Manager Reviewing Cloud Expenditure (Sarah, Finance Manager)
* **Context:** Month-end close for a growing mid-sized company ($140k/month cloud spend across AWS and Azure, including an upfront 1-year Reserved Instance purchase made in Q1).
* **Trigger:** Month-end accrual close and CFO variance briefing.
* **Step-by-Step Journey:**
  1. **Reconcile Cash vs. Accrual (`Pulse Overview` / `Cloud Explorer`):** Sarah toggles between **`BilledCost`** (matching the exact AWS and Azure PDF invoice totals for accounts payable) and **`EffectiveCost`** (spreading the Q1 upfront RI prepayment evenly across 12 months for accurate product gross-margin reporting).
  2. **Understand Variance (`Cost Forecasting`):** Sarah reviews actual vs. forecast for the month (+8.4% over budget). The variance breakdown highlights that $7,200 of the overrun came from a planned load-test event (flagged by engineering) while $4,600 came from unbudgeted RDS Multi-AZ expansion in the Checkout Cost Center.
  3. **Export for ERP/Leadership (`Executive Reports`):** Sarah exports a cost-center breakdown CSV and executive summary PDF, complete with billing-period timestamps and raw source lineage IDs for external audit readiness.

### Journey 5: Engineering Manager Investigating an Unexpected Cost Increase (Devon, Engineering Manager)
* **Context:** Manages 4 product squads running microservices on AWS EKS and RDS.
* **Trigger:** Slack alert at 09:15 AM: *"CLOUDPULSE Anomaly: Cost Center `Checkout-API` daily spend +182% ($410 → $1,156/day), confidence High."*
* **Step-by-Step Journey:**
  1. **Triage (`Alerts & Budgets` → `Pulse Overview`):** Devon clicks the Slack deep link into the anomaly detail view. CLOUDPULSE shows historical 30-day baseline (STL + MAD band), the exact anomaly start hour/day, and the confidence score.
  2. **Root Cause Attribution (`Cloud Explorer`):** Instead of raw billing codes alone, CLOUDPULSE pinpoints the top contributors: `AmazonRDS` (`db.r6g.2xlarge` Read Replica created yesterday at 14:22 UTC, +$320/day) and `AmazonEC2` (`EBS gp3 IOPS` provisioned spike on `vol-09a8...`, +$426/day).
  3. **Verify Utilization (`Waste Intelligence`):** Devon sees that the EBS volume's provisioned IOPS were bumped to 16,000 during a debug session by a staging script while average consumed IOPS is <800.
  4. **Remediate & Track (`Optimization Studio` → `Savings Ledger`):** Devon links the finding to Jira, rolls back the staging IOPS configuration in Terraform, and logs the remediation. Within 48 hours, CLOUDPULSE verifies the daily run-rate returned to $425/day and records **$12,780 annualized cost avoidance** in the Savings Ledger.

---

## 4. Knowledge Gaps & Questions Requiring Actual Customer Interviews

Because no primary customer interviews have been conducted yet, the following critical questions must be tested during Stage 1.5 / Stage 2 customer discovery interviews:

1. **Startup Onboarding Friction:** At what exact monthly spend threshold ($2k, $5k, $15k?) do startup CTOs move from manual CSV/Parquet uploads to setting up read-only cross-account IAM roles?
2. **Trust Threshold for Recommendations:** What specific utilization window (7, 14, or 30 days) and percentile metrics (P95 vs. P99 CPU/Memory) do Engineering Managers require before approving a rightsizing ticket?
3. **Savings Verification Methodology:** How should CLOUDPULSE attribute realized savings when underlying workload traffic grows or shrinks simultaneously after an optimization is applied (e.g., unit-normalized cost vs. raw baseline)?
4. **Pricing Sensitivity:** Do mid-market buyers strongly prefer flat tiered pricing (Finout-style) or spend-bracketed self-serve tiers (Vantage-style), and is per-seat pricing a dealbreaker for Finance + Engineering collaboration?
5. **Multi-Cloud Depth:** Among multi-cloud buyers, how often do they compare workloads across providers versus simply wanting unified governance and consolidated reporting across separate clouds?
6. **Upload-Only Workflows:** How many prospects (especially security-sensitive enterprises or quick evaluators) want to evaluate CLOUDPULSE solely by uploading a historical billing export before granting any live cloud read-only access?
