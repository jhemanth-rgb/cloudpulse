# CLOUDPULSE — Frontend Architecture & UI Design System

**Document Status:** Stage 2 Architecture & Engineering Blueprint  
**Framework:** Next.js (App Router) + TypeScript + Tailwind CSS + Apache ECharts  
**Date:** 2026-12-10

---

## 1. Design Language & Layout Principles

* **Dark-Slate Financial Aesthetic:**
  * Canvas background: `#0B0F14`
  * Elevated card/panel surface: `#111722`
  * Hover / active surface: `#182130`
  * Hairline divider: `rgba(255, 255, 255, 0.08)`
  * Primary text `#F1F5F9` (contrast > 14:1), secondary text `#94A3B8` (contrast > 5.5:1 — WCAG AA compliant).
  * **No excessive gradients, glowing neon cards, or decorative visual clutter.** Subtle 1px crisp borders and restrained Framer Motion panel transitions only.
* **Typography:** `Inter` / geometric sans for headings and labels; `JetBrains Mono` / `tabular-nums` (`font-variant-numeric: tabular-nums`) for all costs, percentages, dates, and resource IDs.
* **Accessible Charts (Apache ECharts):**
  * Custom `<PulseChart />` wrapper registering `CanvasRenderer` + `AriaComponent` (`aria: { show: true, decal: { show: true } }`) for screen-reader descriptions and color-blind-safe pattern textures.
  * Responsive resize observer + keyboard-accessible legend toggles + `Intl.NumberFormat` currency tooltips.

---

## 2. Global App Shell & Shared State

* **Global Top Bar:**
  * Organization Switcher + Workspace Badge (`Startup` / `Growth` / `Enterprise`).
  * Global Scope Filter (`All Clouds`, `AWS`, `Azure`, `GCP`, `Cost Center`).
  * **Global Cost Basis Toggle:** `Effective Cost (Amortized)` vs. `Billed Cost (Invoice)` synced via URL query params + React Context so Finance and Engineering never misread metrics.
  * **Data Freshness & Parity Pill:** Shows last import timestamp and expands a popover listing provider-level parity notices (e.g., *"Azure ActualCost CSV is unamortized"*).
* **Responsive Navigation:** Collapsible left sidebar on desktop (`≥ 1024px`), slide-over drawer on mobile/tablet (`< 1024px`).

---

## 3. Page Hierarchy (8 Core Pages)

### 1. Login & Onboarding (`/login`, `/onboarding`)
* **Login / Register:** Clean dark card, email/password auth, workspace creation.
* **Guided Onboarding Wizard (Zero-Credential Primary Path):**
  * **Path A (Recommended — 2 min):** Drag-and-drop Billing Export Uploader (AWS CUR 2.0 / FOCUS, Azure CSV, GCP CSV/Parquet, or *Try Sample Multi-Cloud Demo Dataset* button for instant evaluation) with live pipeline stage progress (`Upload → Validate → Parse → Normalize → Aggregate`).
  * **Path B (Read-Only Live Sync):** Step-by-step read-only IAM / Entra / GCP Service Account setup with copyable least-privilege JSON/Terraform snippets and *"Test Read-Only Connection"* probe.

### 2. Pulse Overview (`/overview`) — **OBSERVE & EXPLAIN**
* **Trust Banner:** Active Cost Basis (`EffectiveCost` vs. `BilledCost`), currency, and Data Parity status.
* **4 KPI Cards:** MTD Spend (with prior-period arrow + %), Projected Month-End (P50 + P10–P90 band), Active Anomalies / Budget Burn, and Addressable Waste ↔ Verified Realized Savings.
* **Hero Row:**
  * *Left (65%):* Daily Spend & Forecast Trajectory EChart (stacked by Provider or Service Category + forecast cone + anomaly markers).
  * *Right (35%):* **"Why Spend Changed" PVM Waterfall Card** decomposing period delta into *New Resources*, *Volume Change*, *Rate/Discount Shift*, and *Removed Resources*, linking directly to Cloud Explorer.
* **Bottom Row:** Top 5 Services/Cost Centers table + Top High-Confidence Recommendations preview.

### 3. Cloud Explorer (`/explorer`) — **EXPLAIN**
* **Filter & Group Toolbar:** Date range picker, Group By (`Provider`, `Service Category`, `Service`, `Account/Sub/Project`, `Cost Center`, `Region`, `Charge Category`), Tag key-value filter, and Search.
* **Stacked Breakdown Chart + Sortable Financial Table:** Displays `EffectiveCost`, `BilledCost`, `Usage Quantity`, `% Share`, and `Period Delta`.
* **Slide-Over Raw Lineage Drawer:** Clicking any row fetches `/analytics/records` showing individual `ResourceId`s, `Tags`, `provider_extensions` JSON, and exact `raw_file_id` + `source_row_ref`.

### 4. Waste Intelligence (`/waste`) — **DECIDE**
* **Summary Strip:** Total Addressable Monthly Waste split by Confidence Tier (`High Telemetry`, `Medium Advisor`, `Billing-Only`).
* **Recommendation Queue:** Filterable cards/table showing Recommendation Title, Provider, Resource/Service, Monthly Est. Savings, and Confidence Badge.
* **Evidence Drawer:** Shows billing cost trend, utilization metrics (if CloudWatch/Monitor connected) or explicit `"Billing-only heuristic — connect read-only monitoring for P95 telemetry"` notice, safe Terraform/manual remediation guidance, and lifecycle action buttons (`Triage`, `Mark Implemented`, `Dismiss with Reason`).

### 5. Cost Forecasting (`/forecasting`) — **OBSERVE & GOVERN**
* **Tab 1 — Spend Forecast:** Horizon selector (`30d` / `90d` / `180d`), ECharts historical + `P10 / P50 / P90` confidence fan, `model_name`, `backtest_wape`, and explicit `"Insufficient History (<14 days)"` empty state when applicable.
* **Tab 2 — Anomalies & Budgets:** STL+MAD anomaly feed with expected-band sparkline, `mad_score`, top ≤ 5 contributors, Acknowledge/Resolve actions; plus Budget cards showing MTD burn %, projected breach date, and threshold rules.

### 6. Optimization Studio (`/optimization`) — **SIMULATE**
* **Split Workbench:**
  * *Left Controls:* Select open Waste recommendations (check/uncheck), Commitment Coverage % slider (`0%–90%`, term selector), Non-Prod Off-Hours schedule slider, and Traffic Growth % slider.
  * *Right Live Preview (<300ms):* Side-by-side **Baseline vs. Simulated** ECharts bar/line projection comparing **both `EffectiveCost` (accrual)** and **`BilledCost` (cash impact)** + explicit **Assumptions Disclosure** list + *"Save Scenario"* button.

### 7. Savings Ledger (`/savings-ledger`) — **VERIFY**
* **Accountability KPIs:** Expected Monthly Savings (Implemented) vs. Verified Realized Savings to Date vs. Overall Realization Rate %.
* **Ledger Table:** Lists every implemented recommendation with `Status` badge (`Measuring`, `Verified`, `Partial`, `Reverted`, `Inconclusive`) and `Confounding Factor` pills (e.g., `Volume +24%`).
* **Verification Detail Drawer:** ECharts dual-line chart plotting **Pre-Action 14d Baseline** vs. **Post-Action 30d Actual Daily `EffectiveCost`** so Finance and Engineering see proof of savings.

### 8. Organization Settings (`/settings`) — **GOVERN**
* **Tabbed Administration (RBAC-gated):**
  1. *Cloud Connections:* Upload history + Read-only AWS/Azure/GCP connector cards (`Validate`, `Sync Now`, `Delete`).
  2. *Cost Centers & Rules:* Visual priority-ordered rule builder (`provider`, `sub_account`, `tag` → `Cost Center`) + recompute trigger.
  3. *Members & RBAC:* Member invite & role assignment (`owner`, `admin`, `analyst`, `viewer`).
  4. *Organization & Audit Logs:* Reporting currency, retention window, and searchable immutable Audit Log table.

---

## 4. Reusable Component Architecture (`frontend/src/components/`)

* `layout/`: `AppShell`, `SidebarNav`, `GlobalTopBar`, `CostBasisToggle`, `FreshnessParityPopover`
* `charts/`: `PulseChart` (ECharts + ARIA + decals + resize observer), `WaterfallPVMChart`, `ForecastFanChart`, `BaselineVsActualChart`
* `data/`: `KpiCard`, `FinancialAmount` (currency + `tabular-nums`), `DataTable` (accessible, sortable, responsive), `ConfidenceBadge`, `ConfoundingFlagPill`, `RawLineageDrawer`
* `states/`: `EmptyOnboardingState`, `InsufficientHistoryBanner`, `SkeletonDashboard`, `ActionableErrorBanner`
