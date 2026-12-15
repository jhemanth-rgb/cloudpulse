# CLOUDPULSE — Product Design Direction & UX Architecture

**Document Status:** Stage 1 Discovery Deliverable  
**Access / Research Date:** 2026-12-10  
**Design Mandates:** Distinctive dark-themed visual identity; modern enterprise polish; effortless startup onboarding; rich, readable financial data visualizations; WCAG 2.1 AA accessibility. *No frontend code is created in Stage 1.*

---

## 1. Visual Identity & Dark-Theme Philosophy

CLOUDPULSE should establish an original visual identity centered on **financial precision, signal clarity, and calm authority**—avoiding generic neon "cyberpunk" dashboards or cluttered legacy enterprise tables.

* **Surface Hierarchy (No Pure `#000000`):** Use layered deep slate/charcoal surfaces (e.g., Canvas `#0B0F14`, Elevated Card `#111722`, Interactive/Hover Surface `#182130`, Hairline Borders `rgba(255,255,255,0.08)`) to prevent harsh white-on-black halation during long finance/engineering reviews ([Apache ECharts / WCAG Dark Theme](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFxkaYVZvj4d-OdaKlQ23DiJRxw_jUTAUxkdAk3KnJpT1Qf1KmkZX0oPyaEJUaSvzM86KLgw8BPBBjcKLfU_8BX_ffhwx9TuqrKTnitooKj2lW3r0_j5Bj31HBdzHkkMUrZSXmMhofJT5EoAMaRAJEv-Q==)).
* **Typography & Tabular Discipline:**
  * Clean geometric sans-serif for UI/headings + **monospaced / `tabular-nums`** (`font-variant-numeric: tabular-nums`) on every dollar figure, percentage delta, timestamp, and resource ID so columns align vertically.
  * Minimum `12px` for chart axis labels and `14px` for body copy.
* **Semantic Color System (Color-Blind Safe):**
  * **Pulse Accent** (brand focal point: crisp electric cyan/teal or cool cobalt) strictly for primary actions, active focus states, and selected series—never as decorative noise.
  * **Provider Identities:** Subtle, recognizable, contrast-checked series tokens for AWS, Azure, GCP, OCI, etc.
  * **Financial Deltas:** Never rely on green/red alone; pair semantic colors with directional arrows (`▲ +18.4%`, `▼ -12.1%`), `+`/`-` signs, and Apache ECharts **decal patterns** on multi-series bars/areas for deuteranopia/protanopia accessibility ([Apache ECharts](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFxkaYVZvj4d-OdaKlQ23DiJRxw_jUTAUxkdAk3KnJpT1Qf1KmkZX0oPyaEJUaSvzM86KLgw8BPBBjcKLfU_8BX_ffhwx9TuqrKTnitooKj2lW3r0_j5Bj31HBdzHkkMUrZSXmMhofJT5EoAMaRAJEv-Q==)).

---

## 2. Information Architecture & Navigation Hierarchy

Navigation maps directly to the core decision loop (`OBSERVE → EXPLAIN → DECIDE → SIMULATE → VERIFY`) without burying startup users in enterprise menus.

```
GLOBAL TOP BAR
  ├── Workspace / Organization Switcher
  ├── Global Scope Filter (All Clouds | AWS | Azure | GCP | Cost Center)
  ├── Global Cost Basis Toggle: [Effective Cost (Amortized) ▾ | Billed Cost (Invoice)]
  ├── Data Freshness & Parity Indicator Pill (e.g., "Synced 2h ago · 1 notice")
  └── User Profile / Role Badge

PRIMARY LEFT SIDEBAR (Collapsible, Responsive)
  ├── OBSERVE & EXPLAIN
  │   ├── Pulse Overview          (Executive KPIs, Burn, "What Changed" PVM Card)
  │   ├── Cloud Explorer          (Multi-dimensional Slice & Dice, Raw Lineage)
  │   └── Cost Forecasting        (30/90/180d P10/P50/P90 + Anomaly Baselines)
  ├── DECIDE, SIMULATE & VERIFY
  │   ├── Waste Intelligence      (Evidence-backed findings + Confidence Badges)
  │   ├── Optimization Studio     (Interactive What-If Scenarios)
  │   └── Savings Ledger          (Implemented actions & Verified Realized ROI)
  ├── GOVERN & REPORT
  │   ├── Alerts & Budgets        (Thresholds, Anomaly Feed, Slack/Webhook Rules)
  │   └── Executive Reports       (v1.1 Scheduled & Exportable Summary Packs)
  └── ADMIN
      └── Organization Settings   (Cloud Connectors, File Uploads, Cost Centers, RBAC, Audit Logs)
```

---

## 3. Startup vs. Enterprise Experience (Progressive Disclosure)

| Dimension | Startup / Single-Cloud Experience | Enterprise / Multi-Cloud Experience |
| :--- | :--- | :--- |
| **First-Run Onboarding** | Guided 2-path card: *"Upload a Billing CSV/Parquet (2 mins)"* OR *"Connect 1 Read-Only Cloud Account (5 mins)"*. Auto-creates default Cost Centers by Service/Env. | Multi-account AWS Org / Azure EA-MCA / GCP Org onboarding, bulk Cost Center mapping rules, RBAC/SSO setup, and Admin Audit Log. |
| **Navigation & Clutter** | Unconnected cloud tabs hidden behind a subtle *"+ Add Cloud"* prompt; single-cloud workspaces never show empty multi-cloud comparison shells. | Full cross-cloud comparison matrices, BU-scoped views (`Scoped BU Viewer`), shared-cost split rules, and multi-currency toggle. |
| **Cost Basis Clarity** | Defaults to `EffectiveCost` with an inline tooltip explaining *"Amortized vs. Invoice Cash"* when commitments exist. | Instant global switch between `EffectiveCost` (FinOps/Product) and `BilledCost` (Finance AP tie-out) + parity disclosure banner. |

---

## 4. Dashboard Information Priorities & Key Workflows

### 4.1 Pulse Overview Layout Priority (Top-to-Bottom Visual Hierarchy)
1. **Context & Trust Strip:** Active Cost Basis (`EffectiveCost` vs `BilledCost`), Reporting Currency, and Data Parity / Freshness status.
2. **Primary KPI Row (4 Cards max):**
   * Month-to-Date Spend (vs. prior period delta)
   * Projected Month-End Spend (P50 with P10–P90 range)
   * Active Anomalies / Budget Health
   * Addressable Waste & Verified Realized Savings (linking `Waste Intelligence` ↔ `Savings Ledger`)
3. **Hero Analytical Row (2-Column Asymmetric Split):**
   * *Left (65%):* Daily Spend & Forecast Trajectory Chart (actuals + stacked breakdown + P10/P50/P90 cone + anomaly markers).
   * *Right (35%):* **"Why Spend Changed" (PVM Waterfall / Driver Card)** decomposing period delta into *New Resources*, *Volume Change*, *Rate/Discount Shift*, and *Removed Resources* with one-click deep link to Explorer.
4. **Actionable Triage Row:** Top 5 Cost Centers/Services by spend + Top High-Confidence Optimization Opportunities.

### 4.2 Key User Workflows
* **Investigate a Spike:** Click anomaly marker on Pulse Overview (or Slack deep link) → opens **Cloud Explorer** pre-filtered to anomaly window + PVM driver breakdown → click any resource row → slide-over **Raw Lineage Drawer** showing `ResourceId`, `Tags`, `provider_extensions`, and `source_file_uri`.
* **Act on Waste & Verify:** Open **Waste Intelligence** → inspect Evidence Card (14d P95 CPU/IOPS chart + Confidence Badge) → send to **Optimization Studio** to test combined impact → mark *Implemented* → monitor 30d post-action tracking in **Savings Ledger**.

---

## 5. Data Visualization & Accessibility Requirements

### Apache ECharts Standards
* **Renderer:** Default to `Canvas` renderer for time-series and stacked bar charts (smooth 60fps interaction on dense multi-month datasets).
* **Accessible Configuration:** Register `AriaComponent` (`aria: { show: true, decal: { show: true } }`) on every chart instance so screen readers generate structured summaries and bars/areas carry distinct textures ([Apache ECharts](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFxkaYVZvj4d-OdaKlQ23DiJRxw_jUTAUxkdAk3KnJpT1Qf1KmkZX0oPyaEJUaSvzM86KLgw8BPBBjcKLfU_8BX_ffhwx9TuqrKTnitooKj2lW3r0_j5Bj31HBdzHkkMUrZSXmMhofJT5EoAMaRAJEv-Q==)).
* **Chart Clarity Rules:**
  * Cap stacked legend series to top 6–8 contributors + explicit `"Other"` bucket (avoid unreadable 40-color rainbow stacks).
  * Use `tooltip: { trigger: 'axis' }` with solid dark popover `#1A2230`, 1px high-contrast border, and formatted `Intl.NumberFormat` currency strings.
  * Subtle gridlines (`rgba(255,255,255,0.10)`–`0.12`) and ≥ `2px` stroke width on primary trendlines.

### WCAG 2.1 AA Compliance
* **Contrast:** ≥ `4.5:1` for all body/label text; ≥ `3:1` for large headings, icons, form borders, and chart graphical series (WCAG 1.4.11).
* **Keyboard & Touch Targets:** Full keyboard tab order across filters, charts, and data tables; ≥ `44×44px` hit areas on interactive controls and `dataZoom` handles; visible `:focus-visible` ring.

---

## 6. System States (Empty, Loading, Error, Success)

* **Empty States:**
  * *New Workspace (No Data):* Clear two-column onboarding card (**Upload Billing Export** vs. **Connect Read-Only Cloud**) with sample schema templates and estimated setup time—never a blank `$0.00` chart pretending spend is zero.
  * *No Anomalies / No Waste Found:* Positive confirmation banner (*"No anomalies detected in the last 30 days under current sensitivity"*), plus scope summary so users trust the detector actually ran.
  * *Insufficient Forecast History (< 14 days):* Explicit informative state explaining how many days of history exist and offering a quick historical billing upload link.
* **Loading States:** Structural skeleton loaders matching exact KPI card and chart container heights (preventing layout shift); asynchronous file-upload & connector sync progress tracker with step status (`Uploading → Validating Schema → Normalizing FOCUS → Building Rollups`).
* **Error States:** Actionable, non-cryptic diagnostics (e.g., *"AWS AssumeRole failed: ExternalId mismatch or missing `s3:GetObject` on bucket `my-cur-bucket`"* with copyable IAM fix snippet, or *"Malformed CSV row 412: missing `BillingCurrency`"*).
* **Success States:** Immediate toast + updated Freshness Pill + reconciliation check badge (*"Imported 142,810 rows · `BilledCost` reconciled to $48,210.42"*).
