# CLOUDPULSE — Entity Relationship Diagram

**Document Status:** Stage 2 Architecture & Engineering Blueprint  
**Date:** 2026-12-10  
**Alignment:** 1-to-1 correspondence with [DATABASE_SCHEMA.md](file:///Users/hemanthvenkatakrishna/Downloads/CLOUDPULSE/docs/DATABASE_SCHEMA.md).

---

## 1. Core Identity, Ingestion & Financial Entity-Relationship Diagram

```mermaid
erDiagram
    organizations ||--o{ organization_memberships : "has members"
    users ||--o{ organization_memberships : "belongs to"
    roles ||--o{ organization_memberships : "assigned"
    roles ||--o{ role_permissions : "grants"
    permissions ||--o{ role_permissions : "mapped to"

    organizations ||--o{ cloud_provider_connections : "configures"
    cloud_provider_connections ||--o{ cloud_accounts : "discovers"
    organizations ||--o{ cloud_accounts : "owns"

    organizations ||--o{ cost_centers : "defines"
    cost_centers ||--o{ cost_center_rules : "allocated via"
    organizations ||--o{ cost_center_rules : "scopes"

    organizations ||--o{ raw_billing_files : "stores"
    cloud_provider_connections ||--o{ raw_billing_files : "sources"
    raw_billing_files ||--o{ billing_import_jobs : "processed by"
    cloud_provider_connections ||--o{ billing_import_jobs : "triggers"
    organizations ||--o{ billing_import_jobs : "owns"

    billing_import_jobs ||--o{ canonical_cost_records : "produces"
    raw_billing_files ||--o{ canonical_cost_records : "provenance"
    cost_centers ||--o{ canonical_cost_records : "tagged to"
    organizations ||--o{ canonical_cost_records : "isolates (RLS)"

    billing_import_jobs ||--o{ cost_daily_rollups : "aggregates into"
    cost_centers ||--o{ cost_daily_rollups : "groups"
    organizations ||--o{ cost_daily_rollups : "isolates (RLS)"

    organizations ||--o{ audit_logs : "records"
    users ||--o{ audit_logs : "acts"
```

---

## 2. Intelligence, Simulation & Savings Verification ER Diagram

```mermaid
erDiagram
    organizations ||--o{ budgets : "enforces"
    organizations ||--o{ forecasts : "generates"
    organizations ||--o{ anomalies : "detects"
    organizations ||--o{ optimization_recommendations : "surfaces"
    organizations ||--o{ simulation_scenarios : "models"
    organizations ||--o{ savings_ledger : "tracks"

    users ||--o{ optimization_recommendations : "owns"
    users ||--o{ anomalies : "resolves"
    users ||--o{ simulation_scenarios : "creates"
    users ||--o{ cost_centers : "leads"

    optimization_recommendations ||--|| savings_ledger : "verified by"
```

---

## 3. Cardinality & Key Design Notes

1. **Tenant Root (`organizations.id`):** Every operational and analytical table carries `organization_id` with PostgreSQL `FORCE ROW LEVEL SECURITY`, ensuring that even a compromised query or missing `WHERE` clause cannot cross tenant boundaries.
2. **Lineage Chain:** `canonical_cost_records` links to both `billing_import_jobs(id)` and `raw_billing_files(id)` plus `source_row_ref`, enabling one-click auditability from any `cost_daily_rollups` dashboard cell back to the exact file and line number uploaded or synced.
3. **1-to-1 Verification Contract:** Each `optimization_recommendations` record transitioned to `implemented` spawns exactly one `savings_ledger` record (`UNIQUE (recommendation_id)`), anchoring counterfactual measurement to an immutable pre-action baseline.
4. **Global Non-Tenant Tables:** `users`, `roles`, `permissions`, `role_permissions`, and `fx_rates` do not hold tenant-private financial telemetry; `users` access inside an org is always gated through `organization_memberships`.
