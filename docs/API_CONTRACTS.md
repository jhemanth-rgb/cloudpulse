# CLOUDPULSE — Versioned REST API Contracts (`/api/v1`)

**Document Status:** Stage 2 Architecture & Engineering Blueprint  
**Base URL:** `/api/v1`  
**Date:** 2026-12-10  
**Format:** JSON (`application/json`), ISO 8601 UTC timestamps, decimal strings or `NUMERIC` JSON numbers with exact `currency` field.

---

## 1. Cross-Cutting API Conventions

### Authentication & Tenant Resolution
* **Bearer JWT (`Authorization: Bearer <access_token>`)** or `HttpOnly` secure cookie (`cp_access_token`).
* Active organization derived from `X-Organization-Id` header validated against `organization_memberships` for `jwt.sub` (or defaults to user's primary org). Backend never trusts `organization_id` in query strings or payloads without membership verification.
* Every authenticated request sets `SET LOCAL app.current_tenant_id` in PostgreSQL before running queries.

### Pagination, Filtering & Standard Error Envelope
* **Pagination:** `?limit=50&offset=0` (capped at `limit <= 200`; `total_count` returned in `meta`). Line-item lineage endpoints use keyset cursor `?cursor=<opaque_token>&limit=50`.
* **Standard Error Response (`application/problem+json` style):**
  ```json
  {
    "error": {
      "code": "VALIDATION_ERROR",
      "message": "Invalid billing file header: missing BillingCurrency column.",
      "request_id": "req_01J...",
      "details": {"missing_columns": ["BillingCurrency"]}
    }
  }
  ```
* Standard HTTP codes: `200`, `201`, `202` (async job queued), `400`, `401`, `403` (RBAC denial), `404`, `409` (duplicate checksum/conflict), `422` (Pydantic validation), `429` (`Retry-After` header).

---

## 2. Endpoints by Domain

### 2.1 Authentication (`/api/v1/auth`)
| Method & Path | Auth / Permission | Purpose & Key Request / Response |
| :--- | :--- | :--- |
| `POST /auth/register` | Public (Rate-limited 5/min/IP) | Creates `user` + initial `organization` + `owner` membership. Req: `{email, password, full_name, organization_name, scale_tier?}`. Resp `201`: `{user, organization, access_token}`. |
| `POST /auth/login` | Public (Rate-limited 10/min/IP) | Verifies Argon2id password, logs `auth.login` audit event. Resp `200`: `{access_token, refresh_token, memberships[]}`. |
| `POST /auth/refresh` | Refresh token | Rotates short-lived access token (15m) + refresh token (7d). |
| `GET /auth/me` | Authenticated | Returns current user, active org, resolved role & `permissions[]`. |

### 2.2 Organizations, Members & Cost Centers (`/api/v1/organizations`)
| Method & Path | Permission | Purpose & Key Request / Response |
| :--- | :--- | :--- |
| `GET /organizations/current` | `org:read` | Returns active org profile, `reporting_currency`, `scale_tier`, `retention_months`, and `data_parity_summary`. |
| `PATCH /organizations/current` | `org:manage` (`owner`, `admin`) | Updates org name, `reporting_currency`, `scale_tier`. |
| `GET /organizations/members` | `members:read` (`owner`, `admin`) | Lists org users and assigned roles. |
| `POST /organizations/members` | `members:manage` (`owner`, `admin`) | Invites/adds user with `role_name` (`admin \| analyst \| viewer`). |
| `PATCH /organizations/members/{user_id}` | `members:manage` | Changes member role (only `owner` can assign/demote `owner`). |
| `GET /organizations/cost-centers` | `org:read` | Lists Cost Centers and active virtual mapping rules. |
| `POST /organizations/cost-centers` | `cost_centers:write` (`owner`, `admin`, `analyst`) | Creates Cost Center + rules (`{name, code, rules: [{priority, match_logic}]}`). |
| `POST /organizations/cost-centers/recompute` | `cost_centers:write` | Enqueues async re-evaluation of Cost Center tags across rollups (`202`). |

### 2.3 Cloud Provider Connections (`/api/v1/connections`)
| Method & Path | Permission | Purpose & Key Request / Response |
| :--- | :--- | :--- |
| `GET /connections` | `connectors:read` | Lists connections (never returns decrypted secrets; returns masked config + `capabilities` + `status` + `last_synced_at`). |
| `POST /connections` | `connectors:write` (`owner`, `admin`) | Creates AWS/Azure/GCP read-only connection, encrypts credentials via envelope encryption. Req: `{provider_key, display_name, auth_mode, credentials, config_metadata}`. Resp `201`: `{id, external_id?, status: "pending"}`. |
| `POST /connections/{id}/validate` | `connectors:write` | Enqueues/runs live read-only credential & permission probe. Resp `200`: `{healthy, permissions_verified[], optional_telemetry_enabled, warnings[]}`. |
| `POST /connections/{id}/sync` | `connectors:sync` (`owner`, `admin`, `analyst`) | Triggers manual incremental sync (`202 Accepted`, rate-limited 1/15min/connection). |
| `DELETE /connections/{id}` | `connectors:write` | Deletes connection & purges encrypted credentials; preserves historical imported cost records unless requested. |

### 2.4 Billing Ingestion & Uploads (`/api/v1/ingestion`)
| Method & Path | Permission | Purpose & Key Request / Response |
| :--- | :--- | :--- |
| `POST /ingestion/uploads/presign` | `uploads:create` (`owner`, `admin`, `analyst`) | Validates filename/extension/size (≤ 100 MB default). Resp `200`: `{upload_id, upload_url, method: "PUT" \| "POST", expires_at}`. |
| `POST /ingestion/uploads/complete` | `uploads:create` | Creates `billing_import_jobs` (`queued`) and dispatches ARQ job. Req: `{upload_id, provider_hint?, period_status?: "open" \| "closed"}`. Resp `202`: `{job_id, status}`. |
| `GET /ingestion/jobs` | `org:read` | Paginated list of import jobs with `status`, `detected_schema`, `rows_inserted`, `total_billed_cost`, `reconciliation_delta`, `data_completeness_flags`. |
| `GET /ingestion/jobs/{job_id}` | `org:read` | Detailed job status, error diagnostics, and parity warnings. |
| `GET /ingestion/freshness` | `org:read` | Aggregated provider freshness & data-parity summary across all active providers for top-bar banner. |

### 2.5 Cost Analytics & Explainability (`/api/v1/analytics`)
Common query params: `start_date`, `end_date`, `cost_metric=effective|billed` (default `effective`), `provider_key[]`, `sub_account_id[]`, `service_category[]`, `cost_center_id[]`, `group_by=provider|service|sub_account|cost_center|region|charge_category`.
| Method & Path | Permission | Purpose & Key Request / Response |
| :--- | :--- | :--- |
| `GET /analytics/overview` | `analytics:read` | Powers **Pulse Overview**: MTD spend, prior-period delta, P50/P10/P90 projection, open anomaly count, addressable waste, verified realized savings, and freshness/parity flags. |
| `GET /analytics/timeseries` | `analytics:read` | Daily/monthly stacked time series grouped by `group_by` (`cost_daily_rollups`) + `amortization_status` disclosure. |
| `GET /analytics/breakdown` | `analytics:read` | Paginated dimensional cost table with `billed_cost`, `effective_cost`, `% of total`, and period-over-period delta. |
| `GET /analytics/explain` | `analytics:read` | **PVM Cost Movement Explanation** comparing `[start_date, end_date]` vs `[baseline_start, baseline_end]`. Resp: `{total_delta, components: {new_resources, volume_change, rate_discount_change, removed_resources, fees_credits}, top_drivers[]}`. |
| `GET /analytics/records` | `analytics:read` | Cursor-paginated **raw canonical line-item lineage** (`canonical_cost_records` / DuckDB Parquet) returning `source_row_ref`, `raw_file_id`, `tags`, `provider_extensions`. |

### 2.6 Forecasting, Anomalies & Budgets (`/api/v1/forecasting`, `/api/v1/budgets`)
| Method & Path | Permission | Purpose & Key Request / Response |
| :--- | :--- | :--- |
| `GET /forecasting` | `analytics:read` | Returns latest `forecasts` series (`p10`, `p50`, `p90` points), `model_name`, `history_days_used`, `backtest_wape`, or `{status: "insufficient_history", days_available}`. |
| `POST /forecasting/generate` | `analytics:read` | Triggers on-demand forecast refresh (`?horizon_days=30\|90\|180&cost_metric=effective\|billed`). |
| `GET /anomalies` | `analytics:read` | Lists detected STL+MAD anomalies filtered by `status=open\|resolved`, `severity`, `start_date`. |
| `PATCH /anomalies/{id}` | `waste:triage` (`owner`, `admin`, `analyst`) | Updates anomaly status (`acknowledged \| resolved \| false_positive`). |
| `GET /budgets` & `POST /budgets` | `org:read` / `budgets:write` | CRUD for org/provider/cost-center budgets (`amount_limit`, `alert_thresholds`, `notification_target`). |

### 2.7 Waste Intelligence (`/api/v1/waste`)
| Method & Path | Permission | Purpose & Key Request / Response |
| :--- | :--- | :--- |
| `GET /waste/recommendations` | `analytics:read` | Filterable list of recommendations (`status`, `confidence_tier`, `provider_key`, `recommendation_type`) with `evidence_payload` and `estimated_monthly_savings`. |
| `GET /waste/recommendations/{id}` | `analytics:read` | Full Evidence Card + linked resource billing history. |
| `PATCH /waste/recommendations/{id}` | `waste:triage` (`owner`, `admin`, `analyst`) | Transitions status (`triaged \| in_progress \| implemented \| dismissed`). When `status='implemented'`, requires `implemented_at` and automatically initializes a `savings_ledger` row. |

### 2.8 Optimization Studio (`/api/v1/optimization`)
| Method & Path | Permission | Purpose & Key Request / Response |
| :--- | :--- | :--- |
| `POST /optimization/simulate` | `analytics:read` | Stateless fast simulation (<300ms). Req: `{base_period_days: 30, selected_rec_ids[], commitment_coverage_pct, commitment_term: "1yr_no_upfront"\|"1yr_all_upfront", nonprod_schedule_reduction_pct, growth_pct}`. Resp: `{baseline_billed, baseline_effective, projected_billed, projected_effective, monthly_savings, assumptions_disclosure[]}`. |
| `GET /optimization/scenarios` & `POST /optimization/scenarios` | `analytics:read` / `waste:triage` | Lists and persists named `simulation_scenarios` for comparison. |

### 2.9 Savings Ledger (`/api/v1/savings-ledger`)
| Method & Path | Permission | Purpose & Key Request / Response |
| :--- | :--- | :--- |
| `GET /savings-ledger` | `analytics:read` | Summary KPIs (`total_expected_monthly`, `total_realized_to_date`, `overall_realization_pct`) + paginated `savings_ledger` entries with `verification_status` and `confounding_flags[]`. |
| `GET /savings-ledger/{id}` | `analytics:read` | Daily baseline vs. actual post-action verification time series for chart rendering. |
| `POST /savings-ledger/{id}/reevaluate` | `waste:triage` | Re-runs counterfactual measurement over latest ingested data. |

### 2.10 Audit Logs (`/api/v1/audit-logs`)
| Method & Path | Permission | Purpose & Key Request / Response |
| :--- | :--- | :--- |
| `GET /audit-logs` | `audit:read` (`owner`, `admin`) | Paginated, filterable (`action`, `actor_user_id`, `start_date`, `end_date`) immutable audit trail. |
