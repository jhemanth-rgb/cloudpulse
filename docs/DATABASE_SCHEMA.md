# CLOUDPULSE — Database Schema & Migration Design

**Document Status:** Stage 2 Architecture & Engineering Blueprint  
**Engine:** PostgreSQL 16+  
**Date:** 2026-12-10

---

## 1. Core Database Design Mandates

1. **Tenant Isolation & Forced RLS:** Every tenant-scoped table carries `organization_id UUID NOT NULL` as the leading column in composite indexes and primary keys (where partitioned). All tenant tables have `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY`.
2. **Transaction-Scoped Tenant Context:** API and worker sessions connect as a **non-superuser** role (`cloudpulse_app`, lacking `BYPASSRLS`). Every transaction executes:
   ```sql
   SELECT set_config('app.current_tenant_id', :org_id::text, true);
   ```
   Using `is_local = true` (`SET LOCAL`) guarantees clean reset across PgBouncer transaction pooling.
3. **Exact Financial Arithmetic:** All monetary values use `NUMERIC(18, 6)`—never floating-point `DOUBLE PRECISION` or `REAL`.
4. **Strict Separation of Cost Definitions:** `billed_cost` and `effective_cost` are separate non-null columns (`billed_cost_normalized` and `effective_cost_normalized` store org-currency converted amounts), plus explicit `amortization_status`.
5. **Source-Row Provenance:** Every row in `canonical_cost_records` references `import_job_id`, `raw_file_id`, and `source_row_ref` (line number or Parquet row group/index).

---

## 2. RLS Helper Pattern

```sql
CREATE OR REPLACE FUNCTION app_current_org_id() RETURNS UUID AS $$
  SELECT NULLIF(current_setting('app.current_tenant_id', true), '')::UUID;
$$ LANGUAGE SQL STABLE;
```
Standard policy template applied to every tenant-scoped table:
```sql
ALTER TABLE <table_name> ENABLE ROW LEVEL SECURITY;
ALTER TABLE <table_name> FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_<table_name> ON <table_name>
  USING (organization_id = app_current_org_id())
  WITH CHECK (organization_id = app_current_org_id());
```

---

## 3. Complete PostgreSQL Schema

### 3.1 Identity, Tenancy & RBAC

#### `organizations`
*(RLS allows reading/updating only when `id = app_current_org_id()`, except during explicit auth/org-creation bootstrap via scoped SECURITY DEFINER auth service).*
```sql
CREATE TABLE organizations (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                VARCHAR(160) NOT NULL,
    slug                VARCHAR(100) NOT NULL UNIQUE,
    reporting_currency  CHAR(3) NOT NULL DEFAULT 'USD',
    scale_tier          VARCHAR(32) NOT NULL DEFAULT 'startup', -- startup | growth | enterprise
    retention_months    INT NOT NULL DEFAULT 24 CHECK (retention_months BETWEEN 3 AND 84),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

#### `users`
```sql
CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           VARCHAR(255) NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL, -- Argon2id
    full_name       VARCHAR(160) NOT NULL,
    is_active       BOOLEAN NOT NULL DEFAULT true,
    last_login_at   TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

#### `roles`, `permissions`, `role_permissions`
```sql
CREATE TABLE roles (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        VARCHAR(50) NOT NULL UNIQUE, -- owner | admin | analyst | viewer
    description TEXT NOT NULL,
    is_system   BOOLEAN NOT NULL DEFAULT true
);

CREATE TABLE permissions (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code        VARCHAR(100) NOT NULL UNIQUE, -- e.g. connectors:write, uploads:create, savings:verify
    description TEXT NOT NULL
);

CREATE TABLE role_permissions (
    role_id       UUID NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    permission_id UUID NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
    PRIMARY KEY (role_id, permission_id)
);
```

#### `organization_memberships` *(Tenant-Scoped + RLS)*
```sql
CREATE TABLE organization_memberships (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role_id         UUID NOT NULL REFERENCES roles(id),
    status          VARCHAR(24) NOT NULL DEFAULT 'active', -- active | invited | suspended
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, user_id)
);
CREATE INDEX idx_org_memberships_user ON organization_memberships (user_id, organization_id);
```

---

### 3.2 Cloud Connections, Accounts & Cost Centers

#### `cloud_provider_connections` *(Tenant-Scoped + RLS)*
```sql
CREATE TABLE cloud_provider_connections (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id         UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    provider_key            VARCHAR(32) NOT NULL, -- aws | azure | gcp | oci | coreweave | manual
    display_name            VARCHAR(160) NOT NULL,
    auth_mode               VARCHAR(40) NOT NULL, -- upload_only | aws_iam_role | azure_sp | gcp_sa
    encrypted_credentials   BYTEA,                -- AES-256-GCM envelope ciphertext (NULL for upload_only)
    encrypted_dek           BYTEA,                -- KMS-wrapped DEK
    external_id             VARCHAR(128),         -- Anti-confused-deputy token for AWS
    config_metadata         JSONB NOT NULL DEFAULT '{}'::jsonb, -- bucket/prefix/dataset/scope (non-secret)
    capabilities            JSONB NOT NULL DEFAULT '{}'::jsonb, -- granularity, amortization_supported, etc.
    status                  VARCHAR(32) NOT NULL DEFAULT 'pending', -- pending | healthy | warning | error | paused
    last_synced_at          TIMESTAMPTZ,
    last_error_message      TEXT,
    created_by              UUID REFERENCES users(id),
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_connections_org_provider ON cloud_provider_connections (organization_id, provider_key);
```

#### `cloud_accounts` *(Tenant-Scoped + RLS)*
```sql
CREATE TABLE cloud_accounts (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id         UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    connection_id           UUID REFERENCES cloud_provider_connections(id) ON DELETE SET NULL,
    provider_key            VARCHAR(32) NOT NULL,
    billing_account_id      VARCHAR(160) NOT NULL,
    sub_account_id          VARCHAR(160) NOT NULL DEFAULT '',
    account_name            VARCHAR(200),
    hierarchy_path          JSONB NOT NULL DEFAULT '[]'::jsonb, -- OU / Mgmt Group / GCP Folder path
    first_seen_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, provider_key, billing_account_id, sub_account_id)
);
CREATE INDEX idx_cloud_accounts_org ON cloud_accounts (organization_id, provider_key, sub_account_id);
```

#### `cost_centers` & `cost_center_rules` *(Tenant-Scoped + RLS)*
```sql
CREATE TABLE cost_centers (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name            VARCHAR(120) NOT NULL,
    code            VARCHAR(64) NOT NULL,
    owner_user_id   UUID REFERENCES users(id),
    description     TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, code)
);

CREATE TABLE cost_center_rules (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    cost_center_id  UUID NOT NULL REFERENCES cost_centers(id) ON DELETE CASCADE,
    priority        INT NOT NULL DEFAULT 100,
    match_logic     JSONB NOT NULL, -- e.g. {"provider": "aws", "sub_account_id": "123", "tag_key": "team", "tag_value": "ai"}
    is_active       BOOLEAN NOT NULL DEFAULT true,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_cc_rules_org_priority ON cost_center_rules (organization_id, is_active, priority);
```

---

### 3.3 Billing Ingestion, Raw Files & Canonical Cost Records

#### `raw_billing_files` *(Tenant-Scoped + RLS)*
```sql
CREATE TABLE raw_billing_files (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id     UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    connection_id       UUID REFERENCES cloud_provider_connections(id) ON DELETE SET NULL,
    original_filename   VARCHAR(255) NOT NULL,
    storage_uri         TEXT NOT NULL,
    file_format         VARCHAR(24) NOT NULL, -- csv | csv_gz | parquet
    detected_schema     VARCHAR(48) NOT NULL, -- aws_cur_2_0 | aws_focus_1_2 | azure_focus | azure_actual | azure_amortized | gcp_detailed | gcp_focus | focus_generic
    file_size_bytes     BIGINT NOT NULL CHECK (file_size_bytes > 0),
    sha256_checksum     CHAR(64) NOT NULL,
    uploaded_by         UUID REFERENCES users(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, sha256_checksum)
);
```

#### `billing_import_jobs` *(Tenant-Scoped + RLS)*
```sql
CREATE TABLE billing_import_jobs (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id         UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    connection_id           UUID REFERENCES cloud_provider_connections(id) ON DELETE SET NULL,
    raw_file_id             UUID REFERENCES raw_billing_files(id) ON DELETE SET NULL,
    provider_key            VARCHAR(32) NOT NULL,
    billing_period_start    DATE NOT NULL,
    billing_period_end      DATE NOT NULL,
    period_status           VARCHAR(16) NOT NULL DEFAULT 'open', -- open | closed
    snapshot_version        INT NOT NULL DEFAULT 1,
    is_active_snapshot      BOOLEAN NOT NULL DEFAULT false,
    status                  VARCHAR(24) NOT NULL DEFAULT 'queued', -- queued | validating | parsing | normalizing | deduplicating | storing | aggregating | completed | failed | duplicate_skipped
    rows_read               BIGINT NOT NULL DEFAULT 0,
    rows_inserted           BIGINT NOT NULL DEFAULT 0,
    total_billed_cost       NUMERIC(18, 6) NOT NULL DEFAULT 0,
    total_effective_cost    NUMERIC(18, 6) NOT NULL DEFAULT 0,
    reconciliation_delta    NUMERIC(18, 6) NOT NULL DEFAULT 0,
    data_completeness_flags JSONB NOT NULL DEFAULT '{}'::jsonb, -- e.g. {"amortization": "native_focus", "resource_ids": true}
    canonical_parquet_uri   TEXT,
    error_detail            TEXT,
    started_at              TIMESTAMPTZ,
    completed_at            TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_import_jobs_active ON billing_import_jobs (organization_id, provider_key, billing_period_start, is_active_snapshot);
```

#### `fx_rates` *(Global Reference Table — No Tenant Data)*
```sql
CREATE TABLE fx_rates (
    rate_date       DATE NOT NULL,
    base_currency   CHAR(3) NOT NULL,
    quote_currency  CHAR(3) NOT NULL,
    rate            NUMERIC(18, 8) NOT NULL CHECK (rate > 0),
    source          VARCHAR(64) NOT NULL DEFAULT 'ecb',
    PRIMARY KEY (rate_date, base_currency, quote_currency)
);
```

#### `canonical_cost_records` *(Tenant-Scoped + RLS + Monthly Range Partitioned)*
```sql
CREATE TABLE canonical_cost_records (
    organization_id             UUID NOT NULL,
    id                          UUID NOT NULL DEFAULT gen_random_uuid(),
    import_job_id               UUID NOT NULL REFERENCES billing_import_jobs(id) ON DELETE CASCADE,
    raw_file_id                 UUID REFERENCES raw_billing_files(id) ON DELETE SET NULL,
    source_row_ref              VARCHAR(128) NOT NULL, -- e.g. "row:4821" or "rg:2/row:91"
    idempotency_hash            CHAR(64) NOT NULL,
    schema_version              VARCHAR(24) NOT NULL DEFAULT 'cp_v1_focus_1_2',

    -- Time & Billing Period
    billing_period_start        TIMESTAMPTZ NOT NULL,
    billing_period_end          TIMESTAMPTZ NOT NULL,
    charge_period_start         TIMESTAMPTZ NOT NULL,
    charge_period_end           TIMESTAMPTZ NOT NULL,

    -- Provider & Account Hierarchy
    provider_key                VARCHAR(32) NOT NULL,
    service_provider_name       VARCHAR(128),
    publisher_name              VARCHAR(128),
    billing_account_id          VARCHAR(160) NOT NULL,
    billing_account_name        VARCHAR(200),
    sub_account_id              VARCHAR(160),
    sub_account_name            VARCHAR(200),

    -- Classification & Resource
    service_category            VARCHAR(64) NOT NULL,  -- FOCUS ServiceCategory
    service_name                VARCHAR(160) NOT NULL,
    charge_category             VARCHAR(32) NOT NULL,  -- Usage | Purchase | Tax | Credit | Adjustment
    charge_description          TEXT,
    sku_id                      VARCHAR(200),
    usage_quantity              NUMERIC(24, 8),
    usage_unit                  VARCHAR(64),
    region_id                   VARCHAR(80),
    region_name                 VARCHAR(120),
    resource_id                 VARCHAR(512),
    resource_name               VARCHAR(255),
    resource_type               VARCHAR(128),
    cost_center_id              UUID, -- Resolved via cost_center_rules at aggregation/materialization

    -- Strictly Separated Costs (Native & Normalized)
    billing_currency            CHAR(3) NOT NULL,
    billed_cost                 NUMERIC(18, 6) NOT NULL,
    effective_cost              NUMERIC(18, 6) NOT NULL,
    list_cost                   NUMERIC(18, 6),
    contracted_cost             NUMERIC(18, 6),
    normalized_currency         CHAR(3) NOT NULL DEFAULT 'USD',
    fx_rate_applied             NUMERIC(18, 8) NOT NULL DEFAULT 1.0,
    billed_cost_normalized      NUMERIC(18, 6) NOT NULL,
    effective_cost_normalized   NUMERIC(18, 6) NOT NULL,
    amortization_status         VARCHAR(40) NOT NULL, -- native_focus | derived | unamortized_billed_only

    -- Allocation & Preserved Provider Metadata
    tags                        JSONB NOT NULL DEFAULT '{}'::jsonb,
    provider_extensions         JSONB NOT NULL DEFAULT '{}'::jsonb, -- Preserves unmapped fields & x_* columns
    is_active_snapshot          BOOLEAN NOT NULL DEFAULT true,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT now(),

    PRIMARY KEY (organization_id, charge_period_start, id)
) PARTITION BY RANGE (charge_period_start);

CREATE INDEX idx_canonical_org_active_time ON canonical_cost_records (organization_id, is_active_snapshot, charge_period_start);
CREATE INDEX idx_canonical_org_service ON canonical_cost_records (organization_id, provider_key, service_category, service_name);
CREATE INDEX idx_canonical_org_resource ON canonical_cost_records (organization_id, resource_id) WHERE resource_id IS NOT NULL;
CREATE INDEX idx_canonical_tags_gin ON canonical_cost_records USING GIN (tags jsonb_path_ops);
```

#### `cost_daily_rollups` *(Tenant-Scoped + RLS + Monthly Partitioned)*
Pre-aggregated daily rollup powering <500ms Pulse Overview, Cloud Explorer, Forecasting, and Anomaly Detection queries:
```sql
CREATE TABLE cost_daily_rollups (
    organization_id             UUID NOT NULL,
    usage_date                  DATE NOT NULL,
    provider_key                VARCHAR(32) NOT NULL,
    sub_account_id              VARCHAR(160) NOT NULL DEFAULT '',
    service_category            VARCHAR(64) NOT NULL,
    service_name                VARCHAR(160) NOT NULL,
    charge_category             VARCHAR(32) NOT NULL,
    region_id                   VARCHAR(80) NOT NULL DEFAULT 'global',
    cost_center_id              UUID,
    billing_currency            CHAR(3) NOT NULL,
    normalized_currency         CHAR(3) NOT NULL DEFAULT 'USD',
    billed_cost_normalized      NUMERIC(18, 6) NOT NULL,
    effective_cost_normalized   NUMERIC(18, 6) NOT NULL,
    usage_quantity_sum          NUMERIC(24, 8),
    record_count                BIGINT NOT NULL,
    import_job_id               UUID NOT NULL,
    PRIMARY KEY (organization_id, usage_date, provider_key, sub_account_id, service_name, charge_category, region_id, billing_currency)
) PARTITION BY RANGE (usage_date);

CREATE INDEX idx_rollups_org_date ON cost_daily_rollups (organization_id, usage_date DESC);
CREATE INDEX idx_rollups_org_cc ON cost_daily_rollups (organization_id, cost_center_id, usage_date DESC);
```

---

### 3.4 Intelligence, Budgets, Forecasting & Optimization

#### `budgets` *(Tenant-Scoped + RLS)*
```sql
CREATE TABLE budgets (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id     UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name                VARCHAR(160) NOT NULL,
    scope_type          VARCHAR(32) NOT NULL, -- organization | provider | cost_center
    scope_ref           VARCHAR(160),         -- provider_key or cost_center_id
    period_type         VARCHAR(24) NOT NULL DEFAULT 'monthly', -- monthly | quarterly
    cost_metric         VARCHAR(16) NOT NULL DEFAULT 'effective', -- effective | billed
    amount_limit        NUMERIC(18, 6) NOT NULL CHECK (amount_limit > 0),
    currency            CHAR(3) NOT NULL DEFAULT 'USD',
    alert_thresholds    JSONB NOT NULL DEFAULT '[80, 100]'::jsonb, -- % thresholds
    notification_target JSONB NOT NULL DEFAULT '{}'::jsonb, -- email/slack webhook
    is_active           BOOLEAN NOT NULL DEFAULT true,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

#### `forecasts` *(Tenant-Scoped + RLS)*
```sql
CREATE TABLE forecasts (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id     UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    scope_type          VARCHAR(32) NOT NULL,
    scope_ref           VARCHAR(160),
    cost_metric         VARCHAR(16) NOT NULL DEFAULT 'effective',
    model_name          VARCHAR(64) NOT NULL, -- AutoETS | SeasonalNaive | HoltWinters
    history_days_used   INT NOT NULL,
    backtest_wape       NUMERIC(8, 4),        -- Weighted Absolute Percentage Error
    forecast_horizon_days INT NOT NULL,
    generated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    series_points       JSONB NOT NULL        -- [{date, p10, p50, p90}]
);
CREATE INDEX idx_forecasts_org_scope ON forecasts (organization_id, scope_type, scope_ref, generated_at DESC);
```

#### `anomalies` *(Tenant-Scoped + RLS)*
```sql
CREATE TABLE anomalies (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id         UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    detected_date           DATE NOT NULL,
    scope_type              VARCHAR(32) NOT NULL,
    scope_ref               VARCHAR(160) NOT NULL,
    provider_key            VARCHAR(32),
    service_name            VARCHAR(160),
    cost_metric             VARCHAR(16) NOT NULL DEFAULT 'effective',
    actual_cost             NUMERIC(18, 6) NOT NULL,
    expected_cost           NUMERIC(18, 6) NOT NULL,
    expected_upper_bound    NUMERIC(18, 6) NOT NULL,
    deviation_amount        NUMERIC(18, 6) NOT NULL,
    deviation_pct           NUMERIC(10, 4) NOT NULL,
    mad_score               NUMERIC(10, 4) NOT NULL,
    severity                VARCHAR(16) NOT NULL, -- low | medium | high | critical
    top_contributors        JSONB NOT NULL DEFAULT '[]'::jsonb, -- Top <= 5 ResourceId/SKU drivers
    status                  VARCHAR(24) NOT NULL DEFAULT 'open', -- open | acknowledged | resolved | false_positive
    resolved_by             UUID REFERENCES users(id),
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_anomalies_org_date ON anomalies (organization_id, detected_date DESC, status);
```

#### `optimization_recommendations` *(Tenant-Scoped + RLS)*
```sql
CREATE TABLE optimization_recommendations (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id             UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    provider_key                VARCHAR(32) NOT NULL,
    sub_account_id              VARCHAR(160),
    resource_id                 VARCHAR(512),
    service_name                VARCHAR(160) NOT NULL,
    recommendation_type         VARCHAR(64) NOT NULL, -- idle_compute | unattached_storage | gp2_to_gp3 | rightsizing | commitment_coverage
    title                       VARCHAR(240) NOT NULL,
    rationale                   TEXT NOT NULL,
    confidence_tier             VARCHAR(24) NOT NULL, -- high_telemetry | medium_advisor | low_billing_only
    evidence_payload            JSONB NOT NULL,       -- {p95_cpu, window_days, billing_30d, advisor_source}
    estimated_monthly_savings   NUMERIC(18, 6) NOT NULL CHECK (estimated_monthly_savings >= 0),
    currency                    CHAR(3) NOT NULL DEFAULT 'USD',
    status                      VARCHAR(24) NOT NULL DEFAULT 'open', -- open | triaged | in_progress | implemented | verified | dismissed
    owner_user_id               UUID REFERENCES users(id),
    implemented_at              TIMESTAMPTZ,
    dismissed_reason            TEXT,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_recs_org_status ON optimization_recommendations (organization_id, status, confidence_tier);
```

#### `simulation_scenarios` *(Tenant-Scoped + RLS)*
```sql
CREATE TABLE simulation_scenarios (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id             UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name                        VARCHAR(160) NOT NULL,
    description                 TEXT,
    base_period_start           DATE NOT NULL,
    base_period_end             DATE NOT NULL,
    parameters                  JSONB NOT NULL, -- {selected_rec_ids, sp_coverage_pct, growth_pct, nonprod_schedule_pct}
    baseline_monthly_billed     NUMERIC(18, 6) NOT NULL,
    baseline_monthly_effective  NUMERIC(18, 6) NOT NULL,
    projected_monthly_billed    NUMERIC(18, 6) NOT NULL,
    projected_monthly_effective NUMERIC(18, 6) NOT NULL,
    assumptions_disclosure      JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_by                  UUID REFERENCES users(id),
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

#### `savings_ledger` *(Tenant-Scoped + RLS)*
```sql
CREATE TABLE savings_ledger (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id             UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    recommendation_id           UUID NOT NULL UNIQUE REFERENCES optimization_recommendations(id) ON DELETE CASCADE,
    target_scope_filter         JSONB NOT NULL, -- {provider_key, sub_account_id, resource_id, service_name}
    baseline_window_start       DATE NOT NULL,
    baseline_window_end         DATE NOT NULL,
    baseline_daily_effective    NUMERIC(18, 6) NOT NULL,
    verification_window_days    INT NOT NULL DEFAULT 30,
    verification_start_date     DATE NOT NULL,
    verification_end_date       DATE,
    expected_monthly_savings    NUMERIC(18, 6) NOT NULL,
    realized_savings_to_date    NUMERIC(18, 6) NOT NULL DEFAULT 0,
    realization_rate_pct        NUMERIC(8, 2),
    verification_status         VARCHAR(32) NOT NULL DEFAULT 'measuring', -- measuring | verified | partial | reverted | inconclusive
    confounding_flags           JSONB NOT NULL DEFAULT '[]'::jsonb, -- ["volume_increased_gt_20pct", "resource_terminated"]
    last_evaluated_at           TIMESTAMPTZ,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_ledger_org_status ON savings_ledger (organization_id, verification_status);
```

---

### 3.5 Audit Trail

#### `audit_logs` *(Tenant-Scoped + Append-Only RLS)*
```sql
CREATE TABLE audit_logs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    actor_user_id   UUID REFERENCES users(id) ON DELETE SET NULL,
    action          VARCHAR(100) NOT NULL, -- auth.login, connector.created, upload.completed, role.updated, report.exported
    resource_type   VARCHAR(64) NOT NULL,
    resource_id     VARCHAR(160),
    ip_address      INET,
    user_agent      TEXT,
    details         JSONB NOT NULL DEFAULT '{}'::jsonb, -- sanitized diff/metadata (no secrets)
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_audit_org_time ON audit_logs (organization_id, created_at DESC);
-- Revoke UPDATE and DELETE from cloudpulse_app on audit_logs
```

---

## 4. Partitioning & Migration Design

1. **Migration Tooling:** Alembic (`alembic/versions/`) managing versioned DDL, RLS policies, and seed data for `roles`/`permissions`/`role_permissions`.
2. **Monthly Partition Lifecycle:**
   * Initial migration provisions rolling monthly child partitions for `canonical_cost_records` and `cost_daily_rollups` spanning `T - 24 months` through `T + 3 months` plus a `DEFAULT` partition catch-all.
   * A monthly scheduled ARQ maintenance job automatically pre-creates `T + 3 months` partitions and detaches/archives partitions older than `organizations.retention_months` after confirming Object Storage Parquet backup.
3. **Open-Month Replacement Without Downtime:**
   * New import job writes rows with `is_active_snapshot = false` and `import_job_id = :new_job_id`.
   * Inside one serializable/short transaction: mark previous `billing_import_jobs` for `(org_id, provider, billing_period)` as `is_active_snapshot = false`, update prior `canonical_cost_records` rows or delete stale job rows, flip new job + rows to `is_active_snapshot = true`, and atomically refresh `cost_daily_rollups` for that period.
