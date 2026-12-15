# CLOUDPULSE — Billing Ingestion Pipeline Design

**Document Status:** Stage 2 Architecture & Engineering Blueprint  
**Date:** 2026-12-10  
**Pipeline Stages:** `UPLOAD → VALIDATE → PARSE → NORMALIZE → DEDUPLICATE → STORE → AGGREGATE`

---

## 1. Design Goals & Primary Onboarding Posture

Manual billing file upload is CLOUDPULSE's **primary zero-credential onboarding path**, while automated AWS/Azure/GCP connectors feed into the exact same downstream normalization stages starting at `VALIDATE`.

Supported file formats in MVP:
* **CSV** (`.csv`, UTF-8 / UTF-8-BOM)
* **Gzipped CSV** (`.csv.gz`)
* **Apache Parquet** (`.parquet`, Snappy/Zstd/Gzip compressed)

---

## 2. End-to-End Pipeline Architecture

```mermaid
flowchart LR
    A["1. UPLOAD\nPresigned PUT / Local Staging"] --> B["2. VALIDATE\nMagic Bytes, Size, Zip-Bomb, Checksum"]
    B --> C["3. PARSE\nPolars LazyFrame / Streaming Reader"]
    C --> D["4. NORMALIZE\nFOCUS 1.2 + FX + provider_extensions"]
    D --> E["5. DEDUPLICATE\nFile SHA-256 + Period Snapshot + Row Hash"]
    E --> F["6. STORE\nParquet Archive + PG canonical_cost_records"]
    F --> G["7. AGGREGATE\nAtomic cost_daily_rollups + Post-Jobs"]
```

### Stage 1: `UPLOAD`
1. Client requests `POST /api/v1/ingestion/uploads/presign` with `{filename, content_type, file_size_bytes, provider_hint?}`.
2. Backend enforces RBAC (`uploads:create`), rate limits, and hard MVP file ceiling (**100 MB compressed** default, configurable up to 250 MB).
3. Returns a 5-minute pre-signed Object Storage PUT URL targeting `orgs/{org_id}/staging/{upload_uuid}/{sanitized_filename}` (in local Docker dev, uploads stream to MinIO or local API multipart endpoint backed by the same `StorageBackend`).
4. Client calls `POST /api/v1/ingestion/uploads/complete`, creating a `billing_import_jobs` row (`status = 'queued'`) and enqueueing an ARQ Redis job `process_billing_import(job_id)`.

### Stage 2: `VALIDATE`
Worker transitions job to `validating` and executes defensive checks before touching Polars:
1. **Magic-Byte Inspection:**
   * Parquet must start and end with `PAR1` magic bytes.
   * `.csv.gz` must start with `1F 8B`; streaming gzip test verifies expansion ratio ≤ **25:1** and uncompressed size ≤ **500 MB** (aborting zip-bombs immediately).
   * `.csv` must decode cleanly as UTF-8 on initial 64 KB probe and contain a valid header row.
2. **File-Level Deduplication:** Compute SHA-256 checksum over the staged object. Query `raw_billing_files` for `(organization_id, sha256_checksum)`. If already imported cleanly, mark job `duplicate_skipped` with existing `raw_file_id` (idempotent no-op).
3. **Move to Immutable Raw Archive:** Copy validated file to `orgs/{org_id}/raw/{job_id}/{filename}` and insert `raw_billing_files`.

### Stage 3: `PARSE` & Schema Detection
Worker inspects column headers (first 1,000 rows via `polars.scan_parquet(...).collect_schema()` or `polars.scan_csv(..., n_rows=1000)`):

| Signature Columns Detected | `detected_schema` | Amortization Support Flag |
| :--- | :--- | :--- |
| `BilledCost`, `EffectiveCost`, `ChargePeriodStart`, `ServiceName` | `focus_1_x` (AWS/Azure/GCP/Generic) | `native_focus` |
| `line_item_unblended_cost`, `line_item_usage_account_id`, `product` / `resource_tags` | `aws_cur_2_0` | `derived` (via `savings_plan_savings_plan_effective_cost` / `reservation_effective_cost` fallback to unblended) |
| `CostInBillingCurrency`, `EffectivePrice`, `PricingModel`, `BenefitId` / `Amortized` indicators | `azure_amortized_csv` or `azure_actual_csv` | `derived` (amortized) or `unamortized_billed_only` (actual) |
| `cost`, `usage_start_time`, `service.description`, `credits` (with/without `resource.name`) | `gcp_detailed_bq` or `gcp_standard_bq` | `derived` (net of credits) |

* If required cost/time/currency columns are missing, fail fast with a structured `SchemaValidationError` listing missing columns and sample expected headers.
* Row cap check: enforce max **5,000,000 rows** per MVP batch (streaming in 250,000-row Polars batches to keep worker RSS < 512 MB–1 GB).

### Stage 4: `NORMALIZE`
A versioned `SchemaMapper` transforms raw columns into `CanonicalFocusRecord` using Polars expressions:
1. **Strict Cost Separation:**
   * Never merge `billed_cost` and `effective_cost`.
   * For **AWS CUR 2.0:** `billed_cost = line_item_unblended_cost`; `effective_cost = COALESCE(savings_plan_savings_plan_effective_cost, reservation_effective_cost, line_item_net_unblended_cost, line_item_unblended_cost)`.
   * For **Azure ActualCost CSV:** `billed_cost = CostInBillingCurrency`; `effective_cost = CostInBillingCurrency` AND `amortization_status = 'unamortized_billed_only'` (surfaced in UI Data Parity Banner!).
   * For **GCP Detailed Export:** `billed_cost = cost` (gross) and `effective_cost = cost + SUM(credits.amount)` (since GCP credits are negative) with `amortization_status = 'derived'`.
2. **FOCUS 1.0 vs. 1.2 Compatibility:** Accept both `ProviderName` (FOCUS 1.0) and `ServiceProviderName`/`HostProviderName`/`PublisherName` (FOCUS 1.2+).
3. **Preserving Unmapped Provider Fields:** Every column not in the canonical FOCUS projection (e.g., AWS `line_item_operation`, `line_item_usage_type`, Azure `MeterSubCategory`, `BenefitName`, GCP `credits`, `system_labels`) is packed into `provider_extensions` JSONB—**zero silent field loss**.
4. **Tags Normalization:** Flatten `resource_tags` / `labels` / `Tags` JSON into lowercased-key `tags` JSONB (`{"env": "prod", "team": "checkout"}`).
5. **FX Currency Conversion:** Join `(charge_date, billing_currency, org.reporting_currency)` against `fx_rates` to populate `billed_cost_normalized`, `effective_cost_normalized`, and `fx_rate_applied` (identity `1.0` when currencies match).
6. **Provenance & Cost Center Matching:** Attach `raw_file_id`, `import_job_id`, `source_row_ref` (`"row:{n}"` or `"rg:{g}/row:{n}"`), and resolve `cost_center_id` via active `cost_center_rules` sorted by `priority ASC`.

### Stage 5: `DEDUPLICATE` & Open-Month Snapshot Replacement
Cloud providers overwrite open billing periods up to 3x/day (AWS CUR 2.0) or daily (Azure). CLOUDPULSE prevents double-counting via **two layers**:
1. **Row-Level Idempotency Hash:** `sha256(org_id | provider_key | billing_period_start | charge_period_start | sub_account_id | sku_id | resource_id | source_row_ref)` catches duplicate rows within or across overlapping files.
2. **Atomic Open-Month Replacement:**
   * Determine `(billing_period_start, billing_period_end)` covered by the incoming batch.
   * For `period_status = 'open'` (or explicit re-upload overwrite flag), mark prior active `billing_import_jobs` for `(org_id, provider_key, billing_period_start)` as `is_active_snapshot = false`, deactivate/replace prior `canonical_cost_records` rows for that period, and activate the new snapshot atomically inside a single PostgreSQL transaction.

### Stage 6: `STORE`
1. Write normalized Canonical Parquet to Object Storage: `orgs/{org_id}/canonical/provider={provider_key}/billing_period={YYYY-MM}/job-{job_id}.parquet`.
2. Bulk-load into PostgreSQL `canonical_cost_records` using `COPY FROM STDIN` (binary/CSV buffer via `psycopg`/`asyncpg`) inside an RLS-scoped transaction (`SET LOCAL app.current_tenant_id = :org_id`).

### Stage 7: `AGGREGATE` & Post-Processing
1. Rebuild `cost_daily_rollups` for the affected `(org_id, provider_key, billing_period_start)` via SQL `INSERT ... SELECT ... GROUP BY` from the newly active `canonical_cost_records` rows.
2. Upsert discovered `cloud_accounts` hierarchy records.
3. Verify reconciliation: compare `SUM(canonical.billed_cost)` vs. raw file pre-normalization sum; record `reconciliation_delta` (must be `< 0.01%`).
4. Invalidate Redis cache namespace `cp:v1:org:{org_id}:*`.
5. Mark `billing_import_jobs.status = 'completed'` and enqueue downstream ARQ jobs: `run_anomaly_detection(org_id)`, `evaluate_budgets(org_id)`, `refresh_waste_rules(org_id)`, and `evaluate_savings_ledger(org_id)`.

---

## 3. Failure Recovery & Data Freshness Reporting

* **Retry Policy:** Transient DB/storage errors retry up to 3 times with exponential backoff (10s, 30s, 90s). Validation/schema errors fail immediately without retry and save human-readable `error_detail` for UI display.
* **Dead-Letter & Clean Rollback:** Staging rows written before failure are never marked `is_active_snapshot = true`, guaranteeing dashboards never display partial or corrupted imports.
* **Freshness & Completeness API Metadata:** Every `billing_import_jobs` record populates `data_completeness_flags`:
  ```json
  {
    "amortization": "unamortized_billed_only",
    "has_resource_ids": true,
    "granularity": "daily",
    "missing_days_in_period": ["2026-11-18"],
    "parity_warnings": ["Azure ActualCost export lacks commitment amortization; EffectiveCost equals BilledCost."]
  }
  ```
  Surfaced directly in the UI **Data Freshness & Parity Banner**.
