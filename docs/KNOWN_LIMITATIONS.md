# CLOUDPULSE Known Limitations & Free-Tier Boundaries

This document states the exact verified boundaries of CLOUDPULSE on its current zero-cost staging stack (Vercel Hobby, Neon Free, Upstash Free, Private Vercel Blob) and distinguishes staging readiness from commercial SaaS production readiness.

---

## 1. Platform & Free-Tier Quotas

| Provider | Active Plan | Hard Free Allowance | Impact / Guardrail |
|---|---|---|---|
| **Vercel** | Hobby (`ABPFF`) | 100 GB bandwidth/mo, daily cron (`0 2 * * *`), Standard 1 vCPU / 2 GB lambda memory, Large Functions (Beta) `5 GB` limit | No multi-region HA, no SLA, no team seat governance, non-commercial portfolio/demo use only per Vercel Hobby terms. |
| **Vercel Queues** | Hobby | `1,000,000` message sends quota visible, but **`Subscribers are not enabled for this team` (`403`)** | Push queue subscriber functions cannot deploy under current Hobby team/Services setup; resolved via `JOB_RUNNER_MODE=db_durable` on Preview (`180s` job timeout) while preserving `arq` for container workers. |
| **Neon** | Free (`free_v3`) | `512 MB` storage, 100 CU-hours compute/mo, scale-to-zero after inactivity | Restored DB uses `26 MB`. Cold computes add ~`0.5–1.5s` on first connection after idle scale-to-zero. |
| **Upstash Redis** | Free | `500,000` commands/mo, `250 MB` storage, `noeviction` | Idle Redis health-check PINGs are disabled (`0`s interval) on serverless; if quota is exceeded, authentication fails closed (`503 AUTH_REVOCATION_UNAVAILABLE`) to never bypass revoked tokens. |
| **Private Vercel Blob** | Hobby Included | `1 GB` average storage, `10,000` simple ops/mo, `2,000` advanced ops/mo, `10 GB` data transfer | Explorer decouples Parquet DuckDB queries from table pagination/sub-filters to avoid redundant Blob reads; invalid uploads clean up staging blobs immediately. |

---

## 2. Functional & Operational Boundaries

1. **Production Deployment Not Promoted:** `https://cloudpulse-staging.vercel.app` (`dpl_J6QE4gYF1KtfRV8C63ckEYXZChZs`) remains on `main` (`2b5e5c7`) per explicit review gate. Preview env vars (`DATABASE_URL`, `REDIS_URL`, Secrets, Blob store) are intentionally scoped to `preview` (and `development` for Blob).
2. **Cloud Provider Connectors (`aws_iam_role`):** The UI and backend securely store encrypted read-only IAM Role configurations (`AES-GCM` envelope encryption + External ID generation), but live AWS STS AssumeRole / automated scheduled S3 CUR sync requires external customer AWS credentials and a scheduled/daemon poller outside free Hobby limits. Direct manual/CLI export uploads (`.csv`, `.csv.gz`, `.parquet`) are fully active.
3. **Upload Time Horizon in Serverless (`db_durable`):** Because Vercel Hobby lacks background push queue subscribers and container daemons, billing ingestion runs durably within the bounded request (`max 180s`). Very large multi-hundred-MB files (>few hundred thousand rows) should be gzipped or ingested via the Docker ARQ worker (`JOB_RUNNER_MODE=arq`).
4. **Commercial SaaS Readiness:** While core application security, RLS isolation, BFF cookies, and FinOps math meet production design standards, **commercial SaaS operation is NOT compliant on Hobby plans** and would additionally require:
   - Vercel Pro/Enterprise (commercial license, team SLAs, Observability/alerting, Queues/Workers or Fluid scale)
   - Neon Launch/Scale (PITR backups, read replicas, continuous active compute)
   - Upstash Pay-As-You-Go / Pro (SLA, failover)
   - Automated email verification, SSO/SAML, password reset emails, billing/metering integration, and SOC2 operational monitoring.
