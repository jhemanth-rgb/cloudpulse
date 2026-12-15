# CLOUDPULSE — Cloud Provider Connector Design

**Document Status:** Stage 2 Architecture & Engineering Blueprint  
**Date:** 2026-12-10  
**Security Mandate:** Strictly read-only permissions; zero infrastructure mutations; billing file uploads remain the primary zero-credential onboarding path.

---

## 1. Provider-Independent Adapter Contract (`BillingProviderAdapter`)

All cloud integrations implement an abstract Python protocol under `backend/app/modules/adapters/base.py`, decoupling the core platform from provider quirks.

```python
class AdapterCapabilities(BaseModel):
    provider_key: str
    supports_native_focus: bool
    supports_amortized_cost: bool
    granularity: Literal["hourly", "daily", "monthly"]
    supports_resource_ids: bool
    supports_utilization_telemetry: bool
    known_limitations: list[str]

class BillingProviderAdapter(Protocol):
    def get_capabilities(self) -> AdapterCapabilities: ...
    async def validate_credentials(self, creds: DecryptedCredentials, config: dict) -> ConnectionHealth: ...
    async def discover_batches(self, creds: DecryptedCredentials, config: dict, since: datetime | None) -> list[SourceBatch]: ...
    async def fetch_batch_to_staging(self, creds: DecryptedCredentials, batch: SourceBatch, storage: StorageBackend, staging_uri: str) -> RawBatchArtifact: ...
    def build_normalizer(self, detected_schema: str) -> SchemaMapper: ...
    async def fetch_utilization_evidence(self, creds: DecryptedCredentials, resource_ids: list[str], window_days: int) -> list[UtilizationEvidence]: ...
```

**Extensibility Guarantee:** Adding Oracle Cloud Infrastructure (OCI), CoreWeave, or DigitalOcean in v1.1 requires implementing this interface and registering the adapter key in `ADAPTER_REGISTRY`—zero changes to ingestion orchestration, database schema, or frontend explorer components.

---

## 2. Credential Protection & Lifecycle

1. **Zero Plaintext Persistence:** Credentials submitted via `POST /api/v1/connections` are encrypted immediately using **AES-256-GCM** with a per-organization Data Encryption Key (DEK), wrapped by the platform Key Encryption Key (KEK) from environment/KMS.
2. **Ephemeral Decryption:** Decrypted credentials exist only inside worker RAM during `validate_credentials` or `sync_connection` jobs and are never serialized to Redis, logs, or exceptions.
3. **Log Redaction:** Custom `structlog` processor masks `aws_secret_access_key`, `client_secret`, `private_key`, `Authorization`, and `external_id`.

---

## 3. AWS Read-Only Connector Design

* **Authentication:** Cross-account STS `AssumeRole` (`RoleArn` + CLOUDPULSE-generated `ExternalId` UUID preventing Confused Deputy attacks). Zero static IAM access keys.
* **Required Read-Only IAM Policy (Billing Export Ingestion):**
  * `s3:ListBucket` on `arn:aws:s3:::<bucket>` (Condition: `s3:prefix` matching export prefix)
  * `s3:GetObject` on `arn:aws:s3:::<bucket>/<prefix>/*`
* **Optional Read-Only Enrichment Policy:**
  * `arn:aws:iam::aws:policy/CostOptimizationHubReadOnlyAccess`
  * `cloudwatch:GetMetricData`, `cloudwatch:ListMetrics`
  * `organizations:DescribeOrganization`, `organizations:ListAccounts`
* **API Boundaries & Discovery Flow:**
  1. List `metadata/Manifest.json` files under `BILLING_PERIOD=YYYY-MM/` in customer S3 bucket.
  2. Compare manifest `executionId` / `ETag` against latest `billing_import_jobs` cursor.
  3. Stream Parquet/CSV.gz data parts directly into CLOUDPULSE `StorageBackend` staging prefix.
  4. **Never rely on Cost Explorer API for bulk ingestion** (avoids $0.01/request cost and 5 RPS throttling).
* **Pagination, Retries & Rate Limits:**
  * `boto3` `Config(retries={"max_attempts": 5, "mode": "adaptive"})` with exponential backoff + jitter.
  * Batch CloudWatch `GetMetricData` queries (up to 500 metric queries/request) for top waste candidates only.
* **Known Limitations Surfaced:** Data Exports populate forward-only from creation (historical backfill requires AWS Support ticket); GovCloud/China regions lack native FOCUS templates.

---

## 4. Microsoft Azure Read-Only Connector Design

* **Authentication:** Entra ID Service Principal (`tenant_id`, `client_id`, `client_secret` envelope-encrypted; or OIDC workload identity where configured) via `azure-identity` `ClientSecretCredential`.
* **Required Read-Only RBAC Roles:**
  * **`Storage Blob Data Reader`** on the Cost Management Export Storage Account container.
* **Optional Read-Only Enrichment Roles:**
  * **`Cost Management Reader`** (scope metadata) & **`Monitoring Reader`** / **`Reader`** (Azure Advisor & Azure Monitor metrics).
* **API Boundaries & Discovery Flow:**
  1. Paginate blobs in target container using `azure-storage-blob` `ContainerClient.list_blobs(name_starts_with=...)` filtering `manifest.json` files (handling Azure's mandatory chunked file partitioning).
  2. Parse `manifest.json` `blobs[]` array, stream all Parquet/CSV chunks in order, and verify combined SHA-256 before passing to `INGESTION_PIPELINE`.
* **Retries & Rate Limits:**
  * Storage data plane supports up to 20,000 RPS/account; respect HTTP `429` / `503` using Azure SDK exponential retry policy (`Retry-After` header honored).
  * If Cost Management Query API is ever called for metadata, cap concurrency to 2 req/min per scope to avoid strict `429` throttling.
* **Known Limitations Surfaced:** FOCUS exports are unsupported on MOSP (Pay-As-You-Go) and Management Group scopes; most recent 24-hour window is provisional.

---

## 5. Google Cloud Platform (GCP) Read-Only Connector Design

* **Authentication:** Customer-created Service Account JSON (envelope-encrypted) or Workload Identity Federation via `google-auth`.
* **Required Read-Only IAM Roles:**
  * **`roles/bigquery.dataViewer`** on the billing export BigQuery dataset.
  * **`roles/bigquery.jobUser`** on the billing export project.
* **Optional Read-Only Enrichment Roles:**
  * **`roles/billing.viewer`**, **`roles/recommender.computeViewer`**, **`roles/monitoring.viewer`**.
* **API Boundaries & Discovery Flow:**
  1. Inspect BigQuery dataset tables to detect `gcp_billing_export_focus_*` (preferred), `gcp_billing_export_v1_*` (Detailed vs. Standard).
  2. Execute incremental parameterized SQL query using `export_time > @last_cursor` (or rolling 72-hour window for late credit adjustments) **with `QueryJobConfig(maximum_bytes_billed=10_000_000_000)` (10 GB hard safety cap)** so CLOUDPULSE never triggers runaway customer BigQuery scan charges.
  3. Stream BigQuery Arrow/Parquet pages (`bqstorage` or paginated `list_rows`) into `StorageBackend` staging Parquet.
* **Retries & Rate Limits:**
  * Respect BigQuery 50 concurrent interactive queries quota (`google.api_core.retry.Retry` on `403 rateLimitExceeded` / `429`).
* **Known Limitations Surfaced:** Single-region BigQuery datasets have no automatic historical backfill; `US`/`EU` multi-region backfills from start of prior month (up to 5 days); Standard export lacks `resource.name`.

---

## 6. Sync Scheduling & Upload-First Fallback

* **Primary Onboarding Path:** Every organization starts immediately with **Upload Billing Export** (no cloud credentials needed).
* **Live Connector Sync Cadence:** When a read-only connector is active, ARQ scheduler enqueues `sync_cloud_connection` every **8 hours** (matching AWS 3x/day and GCP/Azure daily refresh realities) plus an on-demand *"Sync Now"* button (rate-limited to 1 trigger per 15 minutes per connection).
* **Partial Failure Handling:** If billing export succeeds but optional CloudWatch/Monitor enrichment fails due to missing permissions, billing ingestion **succeeds** and Waste Intelligence degrades recommendations transparently to `low_billing_only` confidence with a warning badge.
