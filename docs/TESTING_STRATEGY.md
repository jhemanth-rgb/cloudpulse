# CLOUDPULSE — Testing Strategy & Quality Gates

**Document Status:** Stage 2 Architecture & Engineering Blueprint  
**Date:** 2026-12-10  
**Goal:** Automated verification across math accuracy, tenant isolation, ingestion reliability, API contracts, and UI flows.

---

## 1. Testing Pyramid & Tooling

| Layer | Tools | Execution Cadence |
| :--- | :--- | :--- |
| **Unit Tests** | `pytest`, `hypothesis` (property tests for PVM/math), `vitest` (frontend utils) | Every commit / PR (< 30s) |
| **Data-Quality & Reconciliation Tests** | `pytest` + synthetic AWS/Azure/GCP/FOCUS Parquet & CSV fixtures | Every PR (< 60s) |
| **Integration & RLS Security Tests** | `pytest` + Dockerized PostgreSQL 16 (`cloudpulse_app` role), Redis, MinIO | Every PR |
| **API Contract Tests** | FastAPI `TestClient` / `httpx.AsyncClient` + Pydantic schema validation | Every PR |
| **Frontend Component & Accessibility Tests** | `vitest` + `@testing-library/react` + `axe-core` | Every PR |
| **End-to-End (E2E) Tests** | **Playwright** against full Docker Compose stack | Main branch & Pre-release |

---

## 2. Detailed Test Coverage by Domain

### 2.1 Unit Tests
* **Financial Arithmetic:** Verify `Decimal` / `NUMERIC(18,6)` conversion, FX rate application, and zero float rounding drift across multi-currency rows.
* **Schema Mappers:** Test AWS CUR 2.0, AWS FOCUS 1.2, Azure Actual, Azure Amortized, GCP Detailed, and Generic FOCUS 1.0/1.2 mappers—asserting `billed_cost` vs. `effective_cost` separation, `amortization_status` flags, and preservation of unmapped columns inside `provider_extensions`.
* **Intelligence Math:**
  * PVM decomposition exact-sum invariant: `new + volume + rate + removed + fees == current_total - baseline_total`.
  * STL+MAD anomaly detector: catches planted 3.5σ+ spike while ignoring single-day outlier baseline corruption and normal weekly weekday/weekend cycles.
  * `StatsForecast` wrapper: returns `insufficient_history` when `< 14` days; returns monotonic `p10 <= p50 <= p90` when `>= 14` days.
  * Savings Ledger counterfactual: verifies `verified`, `partial`, `reverted`, and `volume_increased_gt_20pct` confounding flags on deterministic synthetic series.

### 2.2 Ingestion & Data-Quality Tests
* **Format Matrix:** Upload valid `.csv`, `.csv.gz`, and `.parquet` files end-to-end through `UPLOAD → AGGREGATE`.
* **Reconciliation Gate:** Assert `ABS(SUM(canonical_cost_records.billed_cost) - raw_file_sum) / raw_file_sum < 0.0001` (0.01%).
* **Open-Month Replacement:** Upload Month-Open v1 ($1,000), then upload Month-Open v2 ($1,350 covering the same period) → verify total spend in `cost_daily_rollups` is **$1,350** (not $2,350) and v1 rows are deactivated cleanly.
* **Idempotency:** Re-upload identical file → job completes as `duplicate_skipped` with zero duplicate rows.

### 2.3 Security & RLS Isolation Tests
* **Cross-Tenant Negative Suite:**
  * Seed Org A (`owner_a`, `viewer_a`) and Org B (`owner_b`).
  * Assert Org A cannot read Org B's connections, import jobs, rollups, recommendations, scenarios, savings ledger, or audit logs via API OR direct `cloudpulse_app` SQL query.
  * Assert AAD-bound envelope decryption fails if Org A's DEK/ciphertext is probed under Org B's `organization_id`.
* **RBAC Negative Suite:** Assert `viewer` receives `403` on all mutating endpoints (`uploads:create`, `connections`, `cost_centers`, `waste:triage`, `members`).
* **Upload Abuse Suite:** Test corrupt Parquet header, 30:1 gzip zip-bomb, oversized file claim, and CSV `=CMD|...` formula payload neutralization on export.
* **Read-Only Connector Mock Suite:** Mock `boto3` (AWS S3/CloudWatch), `azure-storage-blob`, and `google-cloud-bigquery` (verifying `maximum_bytes_billed` parameter is always set and retry/backoff triggers on simulated `429` / `ThrottlingException`).

### 2.4 Frontend & E2E Tests (Playwright)
1. **Onboarding & Upload Flow:** Register Startup user → upload sample multi-cloud FOCUS CSV → wait for job completion → verify Pulse Overview KPIs and Data Parity Banner render non-zero reconciled totals.
2. **Explain → Decide → Simulate → Verify Flow:** Click PVM driver on Pulse Overview → drill into Cloud Explorer & open Raw Lineage Drawer → navigate to Waste Intelligence → mark recommendation `Implemented` → inspect Optimization Studio simulation → verify entry appears in Savings Ledger.
3. **Cost Basis Toggle:** Switch `Effective Cost` ↔ `Billed Cost` on Pulse Overview and verify displayed amounts update deterministically.
4. **Accessibility & Responsive Check:** Run `@axe-core/playwright` on all 8 core pages at desktop (`1440×900`) and mobile (`390×844`) viewports with zero critical/serious WCAG 2.1 AA violations.

---

## 3. Release Quality Gate Criteria
No release candidate advances to public demo or production deployment unless:
* 100% of unit, integration, RLS isolation, and RBAC tests pass.
* `pip-audit`, `npm audit --audit-level=high`, `bandit`, and `trivy` report zero unmitigated Critical/High vulnerabilities.
* Playwright E2E core journey passes against a clean Docker Compose build.
