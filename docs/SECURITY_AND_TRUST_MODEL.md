# CLOUDPULSE — Security and Trust Model

**Document Status:** Stage 1 Discovery Deliverable  
**Access / Research Date:** 2026-12-10  
**Core Mandate:** Strictly read-only cloud integrations and zero automated resource modification or deletion in initial release (v1.0). Financial data is treated as confidential corporate telemetry.

---

## 1. Security Principles

1. **Zero Destructive Blast Radius (v1.0):** CLOUDPULSE holds **no write, modify, or delete permissions** on any customer cloud workload, network, database, or billing configuration. Any future automated remediation (v2+) will require separate opt-in authorization, dry-run simulation, approval workflows, and immutable audit trails.
2. **Least-Privilege Read-Only Access:** Every cloud connector requests the narrowest scope needed for billing exports (and optionally monitoring/advisor metadata).
3. **Defense-in-Depth Multi-Tenant Isolation:** Tenant boundaries are enforced simultaneously at JWT/Auth middleware, Application Query Builders, PostgreSQL Row-Level Security (RLS), Redis key prefixing, and Object Storage prefix isolation.
4. **Transparency Over Opaque Magic:** Users see exact IAM/RBAC templates before connecting, exact audit logs of every sync/export, and explicit warnings if a file upload contains unverified or incomplete data.

---

## 2. Read-Only Cloud Provider Permissions Specification

### 2.1 Amazon Web Services (AWS)
* **Auth Mechanism:** Cross-account IAM Role assumption (`sts:AssumeRole`) with a unique, unguessable **`ExternalId`** generated per `organization_id + connection_id` to prevent Confused Deputy attacks. Never request static long-lived `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`.
* **Minimum Required Policy (Billing Only):**
  * `s3:ListBucket` on the customer's designated Data Exports S3 bucket (scoped to export prefix).
  * `s3:GetObject` on `arn:aws:s3:::<export-bucket>/<export-prefix>/*`.
* **Optional Enriched Evidence Policy (Read-Only):**
  * `arn:aws:iam::aws:policy/CostOptimizationHubReadOnlyAccess` (for Cost Optimization Hub recommendations).
  * `cloudwatch:GetMetricData`, `cloudwatch:ListMetrics` (for P95/max CPU/IOPS utilization evidence).
  * `organizations:DescribeOrganization`, `organizations:ListAccounts` (for friendly account name resolution).
* **Explicitly Denied / Never Requested:** `ec2:*`, `rds:*`, `iam:Create*`, `s3:PutObject`, `s3:DeleteObject`, `ce:Create*`, `savingsplans:Create*`.

### 2.2 Microsoft Azure
* **Auth Mechanism:** Customer-created Microsoft Entra ID App Registration / Service Principal (or Federated Workload Identity where supported), scoped to the specific Storage Account & Billing/Subscription scope.
* **Minimum Required RBAC Roles (Read-Only):**
  * **`Storage Blob Data Reader`** scoped strictly to the Cost Management Export storage container.
* **Optional Enriched Evidence Roles (Read-Only):**
  * **`Cost Management Reader`** (to query scope metadata/budgets without creating exports) ([Microsoft Learn](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHXG9U4CiNmrozcC5bvxw77KWR4jL5AluM0LLPFmTH6S9vu6CPTnIDqz42TxEs3Uyhb9cwoqzN9mbB_avA9IjkEVHPRxNFkDpoaYVufVnYrZs6jsLnJr4YCWkg2SE2pVvIBrN49fi7zeZpqpQRM42elAMnOUT-dqAX3MnbcK__pji5uwG40i3UZr0g=)).
  * **`Reader`** / **`Monitoring Reader`** (to retrieve Azure Advisor recommendations and Azure Monitor utilization metrics).
* **Explicitly Denied / Never Requested:** `Contributor`, `Owner`, `Cost Management Contributor`, `Storage Blob Data Contributor`.

### 2.3 Google Cloud Platform (GCP)
* **Auth Mechanism:** Customer-created GCP Service Account (preferring Workload Identity Federation / OIDC impersonation where feasible, or encrypted JSON key stored via envelope encryption).
* **Minimum Required IAM Roles (Read-Only):**
  * **`roles/bigquery.dataViewer`** scoped strictly to the billing export BigQuery dataset.
  * **`roles/bigquery.jobUser`** on the export host project (with maximum-bytes-billed safety cap on every BigQuery read job to prevent surprise customer BigQuery query bills).
* **Optional Enriched Evidence Roles (Read-Only):**
  * **`roles/billing.viewer`** (billing account metadata) ([Google Cloud Docs](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFabeoXvUzb4fZ2_4f3Y9-dxnTxHuHZgW5ovZAU5XInysSLyuc2nZYC2oD_vURDsRc6SpSgOwq-k3LeddJ5QWcnurVs43z0upVX64hv-PLGahYZkyiZhKSf3y3se0LSCrvwJUo1VT2w-5Ql3P8p4jeRC4h1eCwa)).
  * **`roles/recommender.computeViewer`** / **`roles/recommender.cloudAssetViewer`** and **`roles/monitoring.viewer`** (for utilization evidence).

---

## 3. Multi-Tenant Isolation & Backend RBAC

### 3.1 Protection Against Cross-Tenant Data Exposure
1. **Authenticated Tenant Context:** User's active `organization_id` is derived exclusively from verified server-side session/JWT + membership lookup (`organization_memberships`)—never trusted from client-supplied query params or JSON body fields alone.
2. **PostgreSQL Row-Level Security (RLS):**
   * Enabled and **`FORCE ROW LEVEL SECURITY`** applied to all tenant tables.
   * Application connection role is non-superuser and cannot bypass RLS.
   * Every request/worker transaction starts with `BEGIN; SELECT set_config('app.current_tenant_id', :org_id, true);` (`SET LOCAL`) so connection poolers (PgBouncer) never leak tenant context across pooled connections.
3. **Cache & Storage Isolation:**
   * All Redis cache keys strictly prefixed: `cp:v1:org:{organization_id}:...`.
   * Object storage objects strictly partitioned: `orgs/{organization_id}/raw/{batch_id}/...` and `orgs/{organization_id}/canonical/...` with short-lived pre-signed URLs scoped to exact object keys.
4. **Automated CI Isolation Tests:** Mandatory negative test suite asserting Tenant A cannot query, export, trigger sync, or access presigned artifacts belonging to Tenant B.

### 3.2 Backend-Enforced Role-Based Access Control (RBAC)
All permissions are enforced via FastAPI dependency guards (`require_permission(...)`), never merely hidden in React UI:

| Role | View Spend & Explorer | Triage Waste / Run Simulations | Manage Cost Centers & Budgets | Manage Cloud Connectors & Uploads | Manage Users, Roles & Audit Logs |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Viewer** *(Startup/Exec/Eng)* | Yes | Read-only | No | No | No |
| **Engineering Lead** | Yes | Yes (Triage & Simulate) | View only | No | No |
| **Finance / FinOps Analyst** | Yes | Yes | Yes | Upload only | Export Reports |
| **Org Admin** | Yes | Yes | Yes | Yes | Manage non-Owners |
| **Org Owner** | Yes | Yes | Yes | Yes | Full Control & Billing/Delete |
| **Scoped BU Viewer** *(v1.1)* | Scoped Cost Centers only | Scoped only | No | No | No |

---

## 4. Credential Handling, Secret Management & Secure File Uploads

### 4.1 Encrypted Credential & Secret Management
* **Platform Secrets:** API signing keys, DB credentials, and master Key Encryption Keys (KEK) stored in managed secret manager (e.g., AWS KMS / Doppler / Infisical / Vault), never committed to git or logged.
* **Customer Connector Credentials (Envelope Encryption):**
  * Each customer credential payload (Azure client secret / GCP SA JSON / AWS Role ARN + ExternalId) is encrypted using **AES-256-GCM** with a per-organization Data Encryption Key (DEK), and the DEK is wrapped by the platform KEK.
  * Decrypted only transiently inside worker memory during an active sync job; scrubbed from logs via structured PII/secret redaction middleware.

### 4.2 Secure Billing File Uploads & Parsing Hardening
Uploading arbitrary CSV/Gzip/Parquet files introduces parser vulnerabilities, zip bombs, and XSS/CSV-injection risks:
1. **Pre-Signed Direct Upload:** Browser uploads directly to isolated Object Storage staging prefix (`orgs/{org_id}/staging/{upload_id}`) via short-lived (5-min) pre-signed PUT URL with strict `Content-Length` bounds.
2. **File Size & Parsing Limits:**
   * Initial tier limits: max **250 MB** compressed / **1 GB** uncompressed per upload (configurable for enterprise); max **20M rows** per batch; worker memory hard limit (e.g., 2 GB container cap) and parsing timeout (e.g., 180s).
   * Streaming decompression checking decompressed-to-compressed ratio (aborting > 25:1 expansion ratio to defeat zip bombs).
   * Magic-byte & schema validation (`PAR1` header for Parquet, UTF-8 CSV validation) before Polars parsing.
3. **Formula / CSV Injection Sanitization:** Any user-supplied tags, resource names, or descriptions starting with `=`, `+`, `-`, `@` are neutralized on CSV/Excel **re-export** (prefixing or quoting safely) so downloaded CLOUDPULSE reports cannot trigger spreadsheet formula execution.

---

## 5. API Hardening, Audit Trails, Retention & Recovery

* **Rate Limiting:** Redis sliding-window rate limits per IP and per `organization_id` (e.g., Auth endpoints: 10 req/min/IP; Upload presign: 20 req/hr/org; Explorer API: 120 req/min/user) returning standard `429 Retry-After`.
* **Immutable Audit Logs:** Append-only `audit_logs` table (no `UPDATE`/`DELETE` grants to app role) recording `timestamp`, `actor_user_id`, `organization_id`, `action`, `resource_type`, `resource_id`, `ip_address`, `user_agent`, and sanitized diff for:
  * Authentication (login, failed login, MFA/SSO events)
  * RBAC role grants/revocations
  * Cloud connector creation, credential rotation, sync triggers, deletion
  * File uploads, deletions, report exports
* **Backup & Recovery:**
  * PostgreSQL automated daily snapshots + Point-in-Time Recovery (PITR) WAL archiving (RPO ≤ 15 mins, RTO ≤ 2 hours target).
  * Object Storage versioning + server-side encryption (SSE-KMS/AES-256).
  * Quarterly restore drills verified in isolated staging environment.
* **Data Retention & Deletion:**
  * Configurable retention windows (e.g., 13–24 months hot rollups, configurable cold archival); **hard-delete workflow** on organization offboarding purging PostgreSQL rows, Redis keys, KMS-wrapped credentials, and Object Storage objects within 30 days.

---

## 6. Major Security Risks & Mitigations Summary

| Risk | Severity | Mitigation |
| :--- | :---: | :--- |
| Cross-tenant leakage via bug or connection pool reuse | **Critical** | `FORCE ROW LEVEL SECURITY` + `SET LOCAL` per transaction + leading `organization_id` PKs + CI isolation tests |
| Confused Deputy attack on AWS cross-account IAM roles | **High** | Per-connection cryptographically random `ExternalId` enforced in IAM Trust Policy |
| Malicious Parquet/Gzip upload (zip bomb / parser DoS) | **High** | Direct-to-staging upload, magic-byte check, expansion-ratio guard, sandboxed worker RAM/time caps |
| Credential leakage in logs or DB dump | **Critical** | Envelope encryption (AES-256-GCM DEK + KMS KEK) + log redaction filters |
| Accidental customer BigQuery query cost spike | **Medium** | `maximum_bytes_billed` enforced on all BigQuery billing export read jobs + incremental watermark queries |
| Rogue automated action breaking prod | **Eliminated in v1** | Zero write permissions requested or implemented in v1.0 |
