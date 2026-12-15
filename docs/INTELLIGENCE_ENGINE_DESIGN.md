# CLOUDPULSE — Intelligence Engines Design

**Document Status:** Stage 2 Architecture & Engineering Blueprint  
**Date:** 2026-12-10  
**Core Loop:** `OBSERVE → EXPLAIN → DECIDE → SIMULATE → VERIFY`

---

## A. Cost Intelligence Engine (Explainable Cost Movements)

### Purpose
Decompose any period-over-period cost delta (e.g., Current 7d vs. Prior 7d, or Month $M$ vs. Month $M-1$) into mathematically complete, human-readable drivers—without black-box LLM guessing.

### Algorithm: Deterministic Price–Volume–Mix (PVM) Decomposition
* **Inputs:** Active `canonical_cost_records` (or Parquet via DuckDB) for Baseline Period $B$ and Comparison Period $C$, filtered by scope (`org_id`, `provider_key`, `cost_center_id`, `cost_metric = effective | billed`).
* **Grouping Key:** `(provider_key, sub_account_id, service_name, sku_id, COALESCE(resource_id, '__account_level__'))`.
* **Calculations per key $i$:**
  * Let $C_B, Q_B$ be total cost and usage quantity in Baseline; $C_C, Q_C$ in Current.
  * Effective unit prices: $P_B = C_B / Q_B$ (when $Q_B > 0$), $P_C = C_C / Q_C$ (when $Q_C > 0$).
  * **Case 1 — New Resource/SKU ($C_B = 0, C_C > 0$):** $\Delta_{\text{new}, i} = C_C$.
  * **Case 2 — Removed Resource/SKU ($C_B > 0, C_C = 0$):** $\Delta_{\text{removed}, i} = -C_B$.
  * **Case 3 — Continuing with Positive Quantity ($Q_B > 0 \land Q_C > 0$):**
    $$\Delta_{\text{volume}, i} = (Q_C - Q_B) \cdot P_B, \quad \Delta_{\text{rate}, i} = (P_C - P_B) \cdot Q_C$$
    Notice $\Delta_{\text{volume}, i} + \Delta_{\text{rate}, i} = C_C - C_B$ **identically**.
  * **Case 4 — Non-quantity charges (Taxes, Credits, Support Fees, $Q=0$):** Classified explicitly as $\Delta_{\text{fee\_or\_credit}, i} = C_C - C_B$.
* **Outputs:**
  * Top-level waterfall summary summing identically to `total_delta`: `{new_resources_delta, volume_delta, rate_discount_delta, removed_resources_delta, fees_credits_delta}`.
  * Ranked top 10 contributing `(service_name, resource_id, driver_category, delta_amount, delta_pct)` items.
* **Evaluation:** Automated invariant test asserting `ABS(SUM(components) - (total_current - total_baseline)) < 0.01` across all test datasets.

---

## B. Waste Intelligence Engine

### Purpose
Surface high-signal cost waste findings with **explicit Evidence Cards** and **honest confidence tiers**—never fabricating utilization data when only billing files were uploaded.

### Rule Catalog (MVP)
| Rule ID | Target Waste Pattern | Billing Signal Required | Telemetry Signal (Optional Enrichment) | Confidence Tier Assignment |
| :--- | :--- | :--- | :--- | :--- |
| `IDLE_COMPUTE` | Running VMs/DBs with negligible activity | Continuous daily compute spend ≥ 14d | CloudWatch/Monitor/GCP P95 CPU < 5% & Network < threshold over 14d | `high_telemetry` if telemetry present; **suppressed or `low_billing_only`** (for dev/non-prod tagged steady 24/7 compute) |
| `UNATTACHED_STORAGE` | Orphaned block volumes / unattached IPs | Persistent volume/IP SKU spend without active compute attachment or explicit `unattached` metadata | Cloud Advisor / Volume `VolumeIdleTime` | `high_telemetry` if advisor/metric confirms; `medium_advisor` / `low_billing_only` otherwise |
| `STORAGE_TIER_UPGRADE` | Legacy AWS EBS `gp2` → `gp3` or cold S3/Blob tiering | `gp2` SKU usage in canonical `sku_id` / `provider_extensions` | Volume IOPS/throughput < `gp3` baseline (3,000 IOPS / 125 MB/s) | **`high_telemetry`** (deterministic 20% base GB price reduction when within baseline IOPS) or `medium_advisor` (billing SKU deterministic) |
| `NONPROD_24X7` | Dev/staging/sandbox instances running 168 hrs/week | `tags` (`env in {dev, staging, test}`) + flat hourly usage count = 24h/day | Weekday-only activity pattern | `medium_advisor` / `low_billing_only` |
| `COMMITMENT_GAP` | High steady on-demand baseline spend without RI/SP/CUD | Steady 30-day minimum daily on-demand compute floor (`MIN(daily_on_demand)`) | N/A (purely billing-deterministic) | **`high_telemetry`** (mathematically derived from steady on-demand floor) |

### Output Schema
Each finding writes to `optimization_recommendations` with structured `evidence_payload`:
```json
{
  "billing_30d_cost": 412.50,
  "window_days": 14,
  "telemetry_attached": true,
  "metrics": {"cpu_p95_pct": 3.2, "cpu_max_pct": 6.8},
  "data_completeness": "14/14 days observed",
  "non_destructive_action": "Downsize instance or schedule off-hours stop via Terraform"
}
```
* **Evaluation:** Precision audit against synthetic planted-waste test suites (false-positive rate < 10%; zero fabricated telemetry fields when telemetry is absent).

---

## C. Forecasting & Anomaly Detection Engine

### 1. Statistical Forecasting (`StatsForecast`)
* **Inputs:** Daily `cost_daily_rollups` series for `(org_id, scope_type, scope_ref, cost_metric)` over the past 30–365 days.
* **Minimum History Guardrails:**
  * `< 14 days`: **Refuse statistical forecast**; return `status = "insufficient_history"` with days-remaining count.
  * `14–27 days`: Use `SeasonalNaive(season_length=7)` + simple linear/EWMA trend with wide caution badge (`"Limited history: < 28 days"`).
  * `≥ 28 days`: Fit Nixtla `StatsForecast` ensemble (`AutoETS(season_length=7)` primary, `AutoARIMA` fallback if series stationary) producing **P10, P50, and P90** prediction intervals over 30 / 90 / 180-day horizons.
* **Backtest Accuracy Reporting:** Hold out the most recent 7 days (when ≥ 35 days exist) to compute **WAPE** (`SUM(|actual - p50|) / SUM(actual)`) stored on `forecasts.backtest_wape`.
* **Budget Variance Prediction:** Compare MTD actual + remaining-month P50/P90 forecast against `budgets.amount_limit`, triggering proactive *"Projected Budget Breach"* alerts.

### 2. Anomaly Detection (STL + MAD)
* **Inputs:** Daily cost series (≥ 21 days history; fallback to 14-day rolling median if 14–20 days) per `(org_id, scope)`.
* **Algorithm:**
  1. Decompose series via **STL** (`period=7`, robust Loess smoothing) into $Y_t = T_t + S_t + R_t$ (trend + weekly seasonality + residual).
  2. Compute robust scale over trailing 30 residuals using **Median Absolute Deviation (MAD)**:
     $$\text{MAD} = \text{median}(|R_i - \text{median}(R)|), \quad \sigma_{\text{robust}} = 1.4826 \times \text{MAD}$$
  3. Compute modified Z-score for latest day $t$: $z_t = (R_t - \text{median}(R)) / \max(\sigma_{\text{robust}}, \epsilon)$.
  4. **Dual-Gate Threshold (Prevents Alert Fatigue):** Flag anomaly only if **$z_t \ge 3.5$** AND **absolute dollar excess $(Y_t - \hat{Y}_t) \ge \max(\$25, 0.15 \times \hat{Y}_t)$**.
  5. **Root-Cause Attribution:** Run PVM comparison for day $t$ vs. prior 7-day same-weekday average to populate `anomalies.top_contributors` (top ≤ 5 services/resources).

---

## D. Optimization Studio (What-If Scenario Simulation)

* **Inputs:** Tenant's baseline 30-day usage rollup + user-selected levers:
  1. Toggle individual `optimization_recommendations` (`selected_rec_ids`).
  2. Commitment Coverage Target Slider (`0% → 90%` on steady on-demand compute, modeling ~28%–35% 1-yr No-Upfront vs. ~40% All-Upfront discount assumptions—clearly labeled!).
  3. Non-Production Off-Hours Schedule (`e.g. 12 hrs/day + weekends = 64% runtime reduction` applied strictly to `env=dev/staging` tagged scope).
  4. Workload Growth Multiplier (`-20%` to `+100%`).
* **Outputs:** Side-by-side baseline vs. simulated monthly/12-month **`BilledCost`** (reflecting upfront commitment cash spike if All-Upfront selected) AND **`EffectiveCost`** (reflecting amortized run-rate), plus `assumptions_disclosure[]`.
* **Evaluation:** Deterministic latency < 300ms per scenario calculation; mathematical consistency between toggled recommendations and delta sums.

---

## E. Savings Ledger (Counterfactual Verification Engine)

### Recommendation Lifecycle State Machine
`open → triaged → in_progress → implemented → [measuring (30d)] → verified | partial | reverted | inconclusive`

### Counterfactual Attribution Algorithm
When a user marks a recommendation `implemented` (recording `implemented_at` date $T_0$ and `target_scope_filter`):
1. **Immutable Baseline Snapshot:** Compute `baseline_daily_effective` = mean daily `effective_cost_normalized` over $[T_0 - 14\text{d}, T_0 - 1\text{d}]$ (excluding anomaly outliers if flagged). Also capture `baseline_daily_quantity` over the same scope.
2. **Post-Action Measurement Window ($[T_0 + 1\text{d}, T_0 + 30\text{d}]$):** Evaluated daily after each billing import job:
   $$\text{Realized Savings}_t = \max(0, \text{baseline\_daily\_effective} - \text{actual\_daily\_effective}_t)$$
   *(Note: If actual cost exceeds baseline, record negative/zero net savings and evaluate revert/growth).*
3. **Confounding-Factor Detection (Honest Attribution):**
   * **`volume_increased_gt_20pct`:** Post-action `usage_quantity` rose > 20% (organic traffic growth masking optimization savings—status labeled `inconclusive` or `partial` with explanation, never hidden!).
   * **`resource_terminated`:** Target `resource_id` dropped to `$0` immediately after $T_0$ (savings valid if action was deletion; flagged for confirmation if replaced by another instance ID).
   * **`reverted_to_baseline`:** Post-action cost dropped for ≥ 3 days then returned within ±10% of `baseline_daily_effective` (marks `verification_status = 'reverted'`).
   * **`insufficient_post_data`:** Fewer than 7 post-implementation days ingested yet (`verification_status = 'measuring'`).
4. **Verification Verdict at Day 30:**
   * `verified`: Realization ratio $\ge 80\%$ of `expected_monthly_savings` with no revert flag.
   * `partial`: Realization ratio $25\%–79\%$.
   * `reverted`: Returned to baseline.
   * `inconclusive`: Confounding volume shift > 20% or missing post-data.
