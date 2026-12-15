# CLOUDPULSE — Security Implementation Plan

**Document Status:** Stage 2 Architecture & Engineering Blueprint  
**Date:** 2026-12-10  
**Scope:** Concrete, testable security controls for MVP and CI/CD verification.

---

## 1. Authentication & Backend-Enforced RBAC

### Authentication Flow
* Passwords hashed with **Argon2id** (`argon2-cffi`, time cost ≥ 2, memory ≥ 64 MB).
* Short-lived **JWT Access Tokens** (15 min, HS256/EdDSA signed with rotated platform secret) + opaque **Refresh Tokens** (hashed with SHA-256 in DB/Redis, rotated on use with reuse detection).
* Cookies configured `HttpOnly`, `Secure` (prod), `SameSite=Lax`, CSRF protection on cookie-authenticated state-changing endpoints.

### RBAC Permission Matrix (Backend Enforcement)
Every FastAPI route declares `Depends(require_permission("code"))` backed by cached `role_permissions` lookup:

| Permission Code | `viewer` | `analyst` | `admin` | `owner` |
| :--- | :---: | :---: | :---: | :---: |
| `org:read`, `analytics:read` | Allow | Allow | Allow | Allow |
| `uploads:create`, `cost_centers:write`, `budgets:write`, `waste:triage`, `connectors:sync` | Deny (403) | Allow | Allow | Allow |
| `connectors:read`, `connectors:write`, `audit:read`, `members:read`, `members:manage` (non-owner) | Deny (403) | Deny (403) | Allow | Allow |
| `org:manage` (delete org, assign `owner`) | Deny (403) | Deny (403) | Deny (403) | Allow |

---

## 2. Tenant Isolation & PostgreSQL RLS Verification

### Enforcement Mechanics
1. Application DB user (`cloudpulse_app`) is provisioned **without** `SUPERUSER` or `BYPASSRLS`.
2. FastAPI DB session dependency opens a transaction and executes `SELECT set_config('app.current_tenant_id', :org_id, true)` before yielding the session.
3. All tenant tables enforce `ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY`.
4. **Defense-in-Depth:** SQLAlchemy repository methods *also* include `.where(Model.organization_id == ctx.org_id)` AND Redis keys enforce `cp:v1:org:{org_id}:...` AND Object Storage prefixes enforce `orgs/{org_id}/...`.

### Mandatory Verification Tests
* **Direct SQL Bypass Probe:** Integration test connects as `cloudpulse_app`, sets `app.current_tenant_id = org_A`, attempts raw `SELECT * FROM canonical_cost_records WHERE organization_id = :org_B` → must return **0 rows**; attempts `INSERT` with `organization_id = org_B` → must fail with PostgreSQL RLS violation (`42501`).
* **Unset Context Probe:** Attempting any query without setting `app.current_tenant_id` returns **0 rows** on reads and fails on writes (`app_current_org_id()` returns `NULL`).
* **Connection Pool Bleed Test:** Run concurrent Tenant A / Tenant B requests through PgBouncer/SQLAlchemy pool and assert zero cross-tenant leakage.

---

## 3. Encryption at Rest, In Transit & Cloud Credential Protection

* **In Transit:** TLS 1.2+ enforced at Vercel edge, Railway/Render TLS termination, Postgres `sslmode=require`, and Redis TLS (`rediss://`) in production.
* **At Rest:**
  * Managed Postgres disk encryption + Object Storage SSE-S3/SSE-KMS.
  * **Cloud Connector Envelope Encryption:**
    1. Generate random 256-bit DEK per credential payload.
    2. Encrypt JSON credentials using **AES-256-GCM** (random 96-bit nonce + AAD bound to `organization_id|connection_id` so ciphertext cannot be transplanted across tenants!).
    3. Wrap DEK using platform KEK (from KMS or 256-bit `CLOUDPULSE_MASTER_KEK` env secret in MVP).
    4. Store `encrypted_credentials` and `encrypted_dek` in `cloud_provider_connections`.
* **Read-Only Cloud Guarantee:** Automated static check in CI ensures zero write-capable IAM/SDK calls (`put_object`, `terminate_instances`, `create_savings_plan`, etc.) exist in `backend/app/modules/adapters/`.

---

## 4. Upload Abuse Prevention & Sanitization

1. **Extension & Content-Type Allowlist:** `.csv`, `.csv.gz`, `.parquet` only.
2. **Size & Row Limits:** Presigned URL enforces max `Content-Length` (`100 MB` MVP default); worker enforces max `500 MB` uncompressed and `5,000,000` rows.
3. **Zip-Bomb Protection:** Streaming gzip reader aborts if decompressed bytes exceed `25x` compressed size or `500 MB`.
4. **Magic-Byte Verification:** Reject files failing `PAR1` (Parquet), `1F 8B` (Gzip), or UTF-8 CSV header checks before passing to Polars.
5. **CSV Formula Injection Neutralization:** When exporting CSV reports from Explorer or Savings Ledger, any cell beginning with `=`, `+`, `-`, `@`, `\t`, or `\r` is prefixed with `'` or safely neutralized.

---

## 5. API Rate Limiting, Auditability & Supply-Chain Scanning

* **Redis Sliding-Window Rate Limiting:**
  * `POST /auth/login` & `/register`: 10 req/min/IP.
  * `POST /ingestion/uploads/presign`: 20 req/hour/organization.
  * `POST /connections/{id}/sync`: 1 req/15 min/connection.
  * General `/analytics/*` endpoints: 120 req/min/user.
* **Immutable Audit Trail:** `REVOKE UPDATE, DELETE ON audit_logs FROM cloudpulse_app;` enforced in Alembic migration. Logs every login, failed login, role change, connector CRUD, upload completion, and export.
* **CI Dependency & Container Scanning:**
  * Python linting & security static analysis: `ruff` + `bandit` (fail on high-severity issues).
  * Dependency vulnerability audits on every PR: `pip-audit` (backend) and `npm audit --audit-level=high` (frontend).
  * Container image & secret scanning in GitHub Actions: `trivy` (filesystem + Docker image) and `gitleaks` (secret detection).
