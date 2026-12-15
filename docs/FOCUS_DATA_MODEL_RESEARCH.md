# CLOUDPULSE — FOCUS Specification & Canonical Data Model Research

**Document Status:** Stage 1 Discovery Deliverable  
**Access / Research Date:** 2026-12-10  
**Evidence Basis:** FinOps Foundation FOCUS specifications (v1.0–v1.4) and official AWS, Microsoft Azure, and Google Cloud FOCUS export documentation.

---

## 1. FOCUS Specification Evolution (2024–2026)

The **FinOps Open Cost and Usage Specification (FOCUS)** is an open-source billing schema maintained by the FinOps Foundation under the Linux Foundation ([FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEmPFqD-RzRJtl3n5eZuf4R99HoZHL7jbk6x_wudxvx4Fktn4SD3HdaViyR5tSRUPhVnshsaRapnPoGFLUjpNkiiGZrpsqrimUQyVJVJhB_d3solpbZ8w1Lh-A0HlE=)):

| Version | Release / Ratification Date | Key Additions & Scope |
| :--- | :--- | :--- |
| **FOCUS 1.0** | June 20, 2024 | Baseline cloud billing schema: `BilledCost`, `EffectiveCost`, `ListCost`, `ContractedCost`, `BillingAccountId`, `SubAccountId`, `ChargeCategory`, `ServiceCategory`, `Tags` ([FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHbngSSjngDYIdqe9RetFwEMrMFId6IGVRIbEKRiRzvv4_tV96N0NaIaCbaOf4lSARdxp8wjLbXmmTEQDVBflVyTYqrjMlACzE5UvZyXQWyeMT7jj5mrY38OGFSDoe0hLLZv_g_3Em8v4Q=)). |
| **FOCUS 1.1** | November 7, 2024 | Improved ETL metadata, refined `ServiceCategory` single-mapping rules, provider versioning clarity ([FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEm8nmrK1GnNeLmy0EmPwgvP5VucKlW7yMHqXt01Qi_0unZkzFzV-GgDH0T5kdJrOJ1kBwLKpKmwZokLTmaunH6WQCi3YwGfg2ulAKt64wAioitgUI_-MInSbYCq7Uqex2uI1_a7PDrNAM=)). |
| **FOCUS 1.2** | May 29, 2025 | Expanded to SaaS/PaaS & AI virtual currencies (tokens/credits), introduced `InvoiceId`, separated `ServiceProviderName`/`Publisher` semantics ([FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQGxnbVjG0QR21LuZSBqQLlrnpn189HHo01oXSiqeHTivi1xd3qEsMcPUXaTk8tqUWHnLD8XwdmFNKNdlUgncQzpYqOpfXF6tUdzQ33NexjKncPb-KyGCB68CgwaRQ==); [OpsLyft](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQE1MuzTFgi4zpJSjkMaJiN6dK-EnGg9OzNseRQlQ1sg2e1LHb1iSUTzud9ynmekgfooS6J0iXRNlhrA54FQl6sEeBcDjGf7q_9m2FzTFTv195vp8GXsEye5iKK-UL28QjCSs8kZv8lLklaSXpBgDHrXjDYfjSUs7WVz2GpV3InoLJi6CAM=)). |
| **FOCUS 1.3** | December 5, 2025 | Added 13-column `Contract Commitment` supplemental dataset and data freshness/integrity metadata ([FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQG-06a95bls8uJvkhGb3SFMGaZCFluuDvSob2A1AMbopxoS5KxIddPjH3uupMBBUWC9t7lJ9fMZUn8EbOOpjFffVt4JNZ1ApaHLRZhDx0MAmdgV03M5iwDr5f7l22XfcGU-OqUDSp8JOZvJ0i0=)). |
| **FOCUS 1.4** | June 4, 2026 | Added dedicated `Invoice Detail` & `Billing Period` datasets; expanded `Contract Commitment` dataset to 30 columns ([FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHotkmfkzgLt3F4igPjRgpRulB-enA-W5A6NopZL36ly4Y49LQsL1b_MAJHbvRJPc_NrSt089z-eNlSpYUTxva7s4MawpkwyR5QlSrdLumu2xzJowMfNKhALs9BlZTojOwVqrMD30etLKtF6g8=)). |

---

## 2. Core FOCUS Columns Evaluated

| FOCUS Column | Requirement Level (v1.0–1.4) | Definition & Modeling Criticality |
| :--- | :--- | :--- |
| **`BilledCost`** | **Mandatory (Non-null)** | Cash/invoice-basis charge including negotiated discounts, excluding amortization of upfront commitments ([FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEHB-bKw0ncerZNpiYZ3wp3twR4mIDWf3XagFm-yG1b20mC6AKwPr-xyIRzbRWJT2qMTX6b_alD2vDmwGN6_WLFQQMQ1oGv8JKqjXWe6dksqSOLDcCa2MEm70Lf3Y5GBvyyh7CKPFB-gK2qd3YGXws6ZROlp01AOKTpb01Q51WT25wPnNhTTLO-L8U=)). |
| **`EffectiveCost`** | **Mandatory (Non-null)** | Accrual/amortized charge incorporating discounts and proportionally amortized RI/Savings Plan/CUD prepayments; set to `0` on upfront purchase rows to prevent double counting ([FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHCZkdiNjHatnSpwmgD2H11JWDsKj4b4pCpUC-FlzTB_ZtbyRvjzbQ7f9skFig6S1mwsLHyH5Wih9Pf7-adbd3CgN9ZZ4mdrUKJjy29_00r5GdtPXdVPwJ2sc8Pb0b6MvEcQN4DdKw-AoPg8l1tJk3yhoX7FIl54HWQWGh9PR_qQAHP6mJxTudCQLwdfQ==)). |
| **`ListCost` / `ContractedCost`** | Conditional / Optional | Benchmark public list price vs. contracted EDP/MACC rate before commitment amortization. |
| **`BillingCurrency`** | **Mandatory** | ISO 4217 currency code of the provider invoice (`USD`, `EUR`, etc.) ([Microsoft Learn](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHH20GI5rgzQlRCjQk0X6pzEhv1HSaP9s6-wIq2ir3pq9eUO3Ckms6Y2C2thahzdYw3Zx-SyW_a6HXQv3FOSz35jaxeCiIGODuE21yCsihKx9DyVqJYMMiN7TlfWsjOc_Pb7n8lMs6PvH5sOodKiZKba0wyfDqaj_6Nqmc8_CPbpNAEM9ubh5hHu-Y4ARYBgRDbFylxNS00SY6hqzFl)). |
| **`BillingPeriodStart` / `End`** | **Mandatory** | Inclusive/exclusive boundaries of the provider billing cycle. |
| **`ChargePeriodStart` / `End`** | **Mandatory** | Granular usage/charge accrual window (hourly/daily). |
| **`ProviderName`** *(legacy)* / **`ServiceProviderName` & `HostProviderName` / `Publisher`** | Mandatory (evolved in v1.2) | Note: `ProviderName` was deprecated/refined in newer FOCUS versions into `ServiceProviderName` / `Publisher` structures to distinguish the cloud host from marketplace/SaaS publishers ([GitHub FOCUS](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFs4q9XzlMOOP2V-T-NMDI1PrvmRxHbuP1nheV4jvQLhcWur2HphqSCoMD8Uki722FNRKpPoOXim8Ys7eWle98GpO9i6RgS58WRLT8OAFY9T8osovzbFM2jvgbsgckosdj_koI3pKU0gtmfI2YWM5_tAuuhK0wqsCsD5ibQ65PaocrZ8Nzw6sVNYxL1mTgAYTKBwB8=)). |
| **`ServiceName` & `ServiceCategory`** | **Mandatory (Non-null)** | Standardized service category (`Compute`, `Database`, `Storage`, `AI and Machine Learning`, etc.) and provider service name ([FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQETl7kViCgeTUX8RhrGaM0Oes-u_Fe4X7gibPCu8lZQYXdV8zJRZugz15KKKiyBkVQaQmGoAX7QzSoBpwS6LzJdMAt8M7l4tJ0rfgTeLSLhMYPeE5DB3m_qLwY31f1Q_KCK0g6Eoa37v7XdqHhNFS2Nwm5QGpLoqJSoLcPoiBA=)). |
| **`ChargeCategory`** | **Mandatory (Non-null)** | Standardized classification: `Usage`, `Purchase`, `Tax`, `Credit`, `Adjustment` ([FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHBmKNZEAd0cr4tYrLRYBBueitazzgRGS9bP5Kh1JEe60QDLpZrJ3LEb56wuBsRZZGDGCJnOaP2nRk-6cvetxIOPxqwSjU4zC_p2Wh3k3iD3qCL8AlTLM2_qpqw67mIHso1GRmn9f1Acn75uzZBjJiOYpbzf3oHFfIEa645dkvIpDhEpG311g==)). |
| **`ResourceId` / `ResourceName`** | Conditional / Optional (Nullable) | Provider-assigned unique ID (ARN, Azure Resource ID, GCP global name); nullable for account-level fees, taxes, or support plans. |
| **`RegionId` / `RegionName`** | Conditional / Optional | Geographic region; nullable for global services (e.g., CloudFront, Route53, IAM). |
| **`BillingAccountId` & `SubAccountId`** | Mandatory (`BillingAccountId`), Conditional (`SubAccountId`) | Maps Payer/Billing Account and AWS Member Account / Azure Subscription / GCP Project ([FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQGd8O6QwloPhYS7pJxsIgojmrja8ewFTbrrUiXLOvdMAxcKo3WozKFjgVmZResKJgnaxY13iGysKYEjPviQS3l5GgKbOpFXCCYqegN7EtARQ86rq0Ff9mOhnE6sf3krxN1Qalxk-m_TAA01CfP-IbTVCJ8zTN4bWA8VVYCoKw==)). |
| **`Tags`** | Optional | Standardized key-value JSON/map capturing cloud tags/labels ([FinOps Foundation](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFK1UQhrWvlAQCzbcBpoleQdpUMr43S4jOHuyTfI7Daiz2vSF8qejv9ckr5dx8b81rr2nb2d6A6C2WtQ4269116gniG_khNtHaGGlqeadJTzDRHivkMgpvS9Z3AxIt_I71yZF8t_DahGkFMU4m6Er5RtNwzY8iMuSB3Y7IVCK2hnw==)). |

---

## 3. Evaluation: Is FOCUS the Right Normalization Foundation for CLOUDPULSE?

### Verdict: **Yes — FOCUS 1.2 (with forward-compatible v1.3/1.4 extension columns) is the right foundation, WITH explicit guardrails for its limitations.**

**Why FOCUS is ideal:**
1. Native exports from AWS (`FOCUS_1_2_AWS`), Azure (`1.2-preview`), GCP (`gcp_billing_export_focus_*`), OCI, Alibaba Cloud, and CoreWeave mean CLOUDPULSE adapters can consume native FOCUS directly where enabled, or map legacy native exports (CUR 2.0, Azure Actual/Amortized, GCP Detailed) into the identical canonical schema.
2. Enforces non-ambiguous separation of **`BilledCost`** (invoice cash) vs. **`EffectiveCost`** (amortized commitment view).

**Documented Limitations of FOCUS That CLOUDPULSE Must Handle:**
1. **Provider Coverage Gaps:** Azure MOSP (pay-as-you-go) and Management Group scopes do not support FOCUS exports; AWS GovCloud/China lack native FOCUS templates; GCP Standard export lacks resource-level IDs. Adapters must map legacy schemas to canonical FOCUS and mark `data_completeness` / `source_schema_type`.
2. **No Native Virtual Allocation or Organizational Cost Centers:** FOCUS records raw cloud tags (`Tags`), not business-unit reallocation splits for shared Kubernetes/network infrastructure. CLOUDPULSE needs a separate **Virtual Allocation / Cost Center Layer** layered atop canonical records.
3. **No Utilization / Telemetry Metrics:** FOCUS only captures billing/usage quantities, not CPU/Memory/IOPS utilization required for evidence-backed rightsizing. CLOUDPULSE must maintain a separate `resource_telemetry_snapshots` model linked via `ResourceId`.
4. **Provider-Specific Nuances Lost in Flattening:** AWS `line_item_operation`, `savings_plan_arn`, Azure `MeterSubCategory` / `BenefitId`, and GCP `credits[].type` cannot be cleanly represented in standard FOCUS columns alone.

---

## 4. Recommended CLOUDPULSE Canonical Billing Model (`cp_cost_records`)

### 4.1 Standardized Core Columns (FOCUS 1.2 Aligned)
* **Identity & Provenance (CLOUDPULSE System Fields):**
  * `record_id` (deterministic content hash / UUID for idempotency)
  * `organization_id` (tenant key)
  * `provider_connection_id` / `ingestion_batch_id`
  * `source_schema` (e.g., `aws_cur_2_0`, `aws_focus_1_2`, `azure_focus_1_2`, `azure_actual_csv`, `gcp_detailed_bq`, `manual_upload`)
  * `source_file_uri` & `source_row_ref` (file path + row/line identifier for full raw traceability)
* **Time & Currency:**
  * `billing_period_start`, `billing_period_end` (TIMESTAMPTZ)
  * `charge_period_start`, `charge_period_end` (TIMESTAMPTZ — primary partition key)
  * `billing_currency` (ISO 4217 string, preserved natively)
  * `normalized_currency` (org reporting currency, e.g., `USD`), `fx_rate_applied`, `fx_rate_date`
* **Strictly Separated Cost Metrics (`NUMERIC(18, 6)` — never floats):**
  * `billed_cost` (invoice basis in `billing_currency`)
  * `effective_cost` (amortized basis in `billing_currency`)
  * `list_cost` (nullable — when provider exposes list rate)
  * `contracted_cost` (nullable — when provider exposes negotiated rate)
  * `billed_cost_normalized`, `effective_cost_normalized` (converted for multi-currency comparison)
  * `cost_basis_metadata` (flags e.g. `amortization_method`: `native_focus`, `derived_from_actual_amortized`, or `unavailable_billed_only` when an uploaded Standard/Actual file lacks amortization data)
* **Provider & Classification:**
  * `provider_key` (`aws`, `azure`, `gcp`, `oci`, `alibaba`, `coreweave`, `custom`)
  * `service_provider_name`, `publisher_name`
  * `service_category` (FOCUS enum + `Unmapped`), `service_name`
  * `charge_category` (`Usage`, `Purchase`, `Tax`, `Credit`, `Adjustment`)
  * `charge_description`, `sku_id`, `usage_quantity`, `usage_unit`
* **Hierarchy & Resource:**
  * `billing_account_id`, `billing_account_name`
  * `sub_account_id`, `sub_account_name`
  * `region_id`, `region_name`
  * `resource_id`, `resource_name`, `resource_type`
* **Allocation & Extensibility:**
  * `tags` (`JSONB` normalized lowercased key-value map from cloud tags/labels)
  * `provider_extensions` (`JSONB` preserving all unmapped `x_*` and native fields such as AWS `line_item_operation`, `usage_type`, Azure `BenefitName`, GCP `credits` array, OCI compartment OCID)

### 4.2 Design Policies for Data Integrity & Trust

1. **Never Flatten `BilledCost` and `EffectiveCost`:** Every UI query explicitly passes `cost_metric = "effective" | "billed"`. Default analytical view for FinOps/Engineering is `EffectiveCost` (amortized); default Finance reconciliation view highlights `BilledCost` alongside an explicit switch. If an ingested source (e.g., GCP Standard or Azure MOSP ActualCost) lacks separate amortized data, `effective_cost` is **never silently guessed**—it is either explicitly derived via documented rules or flagged as `effective_cost_status = "equals_billed_no_amortization_data"`.
2. **Missing Data Representation:** Unknown strings for optional dimensions (`resource_id`, `region_id`) stay SQL `NULL` (rendered in UI as `"Unassigned / Account-Level"` or `"Global"`, never conflated with empty strings). Missing numeric benchmarks (`list_cost`) remain `NULL` so savings % calculations exclude rows lacking list prices rather than dividing by zero.
3. **Currency Handling:** Store native `billing_currency` amounts losslessly alongside org-reporting-currency converted values using daily ECB/open FX snapshots pinned by `charge_period_start` date, recording `fx_rate_applied` so historical reports remain reproducible.
4. **Duplicate Import & Re-Import Detection:**
   * File-level deduplication: SHA-256 checksum of uploaded files/manifests prevents accidental double uploads.
   * Period-snapshot replacement (critical for AWS CUR 2.0 & Azure daily exports that overwrite open billing months): Each ingestion batch scopes to `(organization_id, provider_connection_id, billing_period_start)` and performs atomic staging-table swap / soft-version superseding (`is_active_snapshot = true`) per billing period rather than naive row-appending.
   * Row-level idempotency key: deterministic hash of `(provider_connection_id, billing_period, charge_period_start, sub_account_id, resource_id, sku_id, line_item_id/source_row_ref)`.
5. **Raw Lineage Traceability:** Every canonical row stores `ingestion_batch_id`, `source_file_uri` (pointing to immutable object storage archive), and `source_row_ref` (Parquet row-group/index or CSV line number) so Finance or auditors can trace any dashboard dollar back to the exact raw vendor line item.
6. **Schema Evolution:** Canonical schema tracks `schema_version` (`cp_v1_focus_1_2`). Provider adapters register explicit versioned mappers (`aws_cur_2_0_v1`, `aws_focus_1_2_v1`). New FOCUS 1.3/1.4 fields (such as `CommitmentDiscount` details) initially land in `provider_extensions` JSONB and promote to first-class columns via backward-compatible migrations without breaking core analytics.
7. **Responsible Cross-Provider Comparison:** Cross-cloud charts compare normalized `ServiceCategory`, `ChargeCategory`, and `EffectiveCost` (converted currency) while displaying a **Data Parity Banner** whenever providers in the filter differ in granularity (e.g., hourly AWS vs. daily Azure, or one provider lacking commitment amortization or resource-level IDs).
