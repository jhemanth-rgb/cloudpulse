# CLOUDPULSE Security & Trust Model

CLOUDPULSE enforces defense-in-depth across browser transport, Next.js BFF boundaries, FastAPI RBAC, PostgreSQL Row-Level Security, encrypted storage, and secret redaction.

---

## 1. Authentication & Session Security

- **Password Hashing:** Argon2id via `argon2-cffi`.
- **Tokens & Storage:**
  - Short-lived HS256 JWT access tokens (`15` min default) and rotating refresh tokens (`7` days).
  - Browser clients use **Next.js BFF HttpOnly cookies** (`cp_access`, `cp_refresh` — unreachable from `document.cookie` / XSS) plus **Double-Submit CSRF (`cp_csrf` + `X-CSRF-Token`)** and Origin checks on mutating BFF requests.
- **Fail-Closed Revocation:** Logout immediately stores JWT `jti` + expiry in Upstash Redis (`cp:v1:revoked_jti:...`) over TLS 1.3. If Redis is unavailable or quota-exhausted during token verification, protected endpoints fail closed with **`503 AUTH_REVOCATION_UNAVAILABLE`**.
- **Demo Session Hardening:** Explore Demo tokens (`is_demo: true`) restrict `viewer` read-only permissions across every mutating route (`403 FORBIDDEN`), allowing only stateless What-If simulation (`POST /api/v1/optimization/simulate`). Demo visitor direct password login and workspace invitations are blocked.

---

## 2. Multi-Tenant Isolation & PostgreSQL RLS

- **RBAC Enforcement:** Permissions (`analytics:read`, `uploads:create`, `budgets:write`, `org:manage`, `members:manage`, `audit:read`, etc.) are checked per request against the active organization membership (`X-Organization-Id`). Privilege escalation (`admin` promoting/inviting `owner`) is blocked (`403`/`422`).
- **PostgreSQL `FORCE ROW LEVEL SECURITY`:**
  - Enabled on `19` tenant-scoped tables/partitions.
  - Every request/worker transaction binds `SELECT set_config('app.current_tenant_id', :org_id, true)`.
  - Runtime role `cloudpulse_app` has `NOBYPASSRLS` and no superuser/owner/DDL privileges.
- **Cross-Tenant Spoofing:** Attempting to query or retry resources across organizations fails with `403 FORBIDDEN` (membership check) or `404 NOT_FOUND` (RLS row invisibility).

---

## 3. Configuration, Storage, Cron & Log Safety

- **Startup Config Guardrails (`backend/app/core/config.py`):** In `staging` or `production`, startup fails fast if:
  - `JWT_SECRET_KEY`, `MASTER_KEK_B64`, or `CRON_SECRET` use dev defaults, `< 32` chars, or `REPLACE_` placeholders.
  - `DATABASE_URL` uses localhost/container hosts or privileged usernames (`neondb_owner`, `postgres`, `cloud_admin`, etc.) or matches `MIGRATION_DATABASE_URL`.
  - `REDIS_URL` lacks `rediss://` TLS, lacks a password, or points to localhost/container hosts.
  - `CORS_ORIGINS` is empty or contains non-`https://` origins.
  - Next.js BFF on `VERCEL=1` throws explicitly (`503 BACKEND_UNCONFIGURED`) instead of falling back to `http://localhost:8000`.
- **Private Object Storage & KMS:**
  - All raw billing files and canonical Parquet snapshots live under `orgs/{organization_id}/...` with `access="private"` (`store_VXPQcCJyCRA1Cgz5`). Traversal (`..`) and cross-tenant keys are rejected.
  - Cloud connector credentials use envelope encryption (`AES-GCM` with per-connection DEK wrapped by `MASTER_KEK_B64`).
- **CSV Export Neutralization & Upload Defenses:**
  - `/api/v1/analytics/export.csv` escapes formula injection prefixes (`=`, `+`, `-`, `@`, tab, CR).
  - Uploads enforce extension/MIME allowlists, `PAR1` / Gzip magic bytes, uncompressed caps, and max `25x` gzip expansion ratio (`ZIP_BOMB_DETECTED`).
- **Audit Log Immutability & Redaction:**
  - `audit_logs` revokes `UPDATE`/`DELETE` from `cloudpulse_app` plus trigger guards.
  - Structured logger scrubs secret keys (`password`, `token`, `secret`, `dsn`, `database_url`, `redis_url`, `blob_read_write_token`, `cron_secret`) and inline URI `://user:pass@` credentials.
