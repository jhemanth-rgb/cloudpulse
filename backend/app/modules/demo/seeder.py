import asyncio
import csv
import io
import secrets
import tempfile
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionFactory, set_tenant_context
from app.core.logging import get_logger
from app.core.security import hash_password
from app.core.storage import get_storage_backend
from app.dependencies.auth import TenantContext
from app.modules.auth import repository as auth_repo
from app.modules.auth.models import User
from app.modules.demo.schemas import DemoWorkspaceKey, DemoWorkspaceProfileOut
from app.modules.forecasting import service as forecasting_service
from app.modules.forecasting.schemas import CreateBudgetRequest, GenerateForecastRequest
from app.modules.ingestion.models import CostCenter, CostCenterRule
from app.modules.ingestion.pipeline import run_ingestion_job
from app.modules.intelligence import service as intelligence_service
from app.modules.optimization import service as optimization_service
from app.modules.optimization.schemas import RecommendationLifecycleRequest, SimulateScenarioRequest
from app.modules.organizations import repository as org_repo

logger = get_logger("cloudpulse.demo_seeder")

DEMO_VISITOR_EMAIL = "demo-visitor@cloudpulse.example.com"


@dataclass(frozen=True)
class DemoCatalogSpec:
    profile_key: DemoWorkspaceKey
    organization_name: str
    slug: str
    scale_tier: str
    reporting_currency: str
    providers: list[str]
    headline: str
    description: str
    highlights: list[str]


DEMO_CATALOG: dict[DemoWorkspaceKey, DemoCatalogSpec] = {
    "startup-aws": DemoCatalogSpec(
        profile_key="startup-aws",
        organization_name="ApexPay Startup Cloud (Demo)",
        slug="demo-apexpay-startup-aws",
        scale_tier="startup",
        reporting_currency="USD",
        providers=["aws"],
        headline="Single-cloud AWS SaaS infrastructure with budget alerts & cost spike detection",
        description=(
            "45 days of synthetic AWS FOCUS billing covering EC2 compute, RDS Postgres, "
            "legacy gp2-to-gp3 storage migration, NAT gateway traffic, and an autoscaling spike."
        ),
        highlights=[
            "AWS autoscaling cost anomaly detected via STL + MAD",
            "Verified EBS gp2 -> gp3 storage tier savings in Savings Ledger",
            "Active monthly budget approaching configured 80% & 100% alert thresholds",
        ],
    ),
    "enterprise-multicloud": DemoCatalogSpec(
        profile_key="enterprise-multicloud",
        organization_name="Meridian Global Retail (Demo)",
        slug="demo-meridian-enterprise-multicloud",
        scale_tier="enterprise",
        reporting_currency="USD",
        providers=["aws", "azure", "gcp"],
        headline="Multi-cloud AWS, Azure & GCP portfolio with cost centers & P10/P50/P90 forecasts",
        description=(
            "45 days of synthetic normalized expenditure spanning three cloud providers, virtual "
            "cost centers, commitment coverage gaps, and What-If scenarios."
        ),
        highlights=[
            "Side-by-side AWS, Azure & GCP cost attribution across accounts & regions",
            "AutoETS multi-cloud forecast with rolling-origin WAPE validation",
            "Saved What-If scenario & counterfactual verification across lifecycle stages",
        ],
    ),
    "ai-gpu-infra": DemoCatalogSpec(
        profile_key="ai-gpu-infra",
        organization_name="SynapseAI Training Labs (Demo)",
        slug="demo-synapseai-gpu-infra",
        scale_tier="growth",
        reporting_currency="USD",
        providers=["aws", "gcp"],
        headline="AI/ML GPU compute clusters, idle training notebooks & checkpoint tiering",
        description=(
            "45 days of synthetic GPU training/inference workloads on AWS p4d/g5 + GCP Vertex AI "
            "with telemetry-backed rightsizing and checkpoint storage optimization."
        ),
        highlights=[
            "Telemetry-verified idle GPU standby cluster & inference pool rightsizing",
            "High-volatility batch training run spikes flagged transparently",
            "Portfolio commitment coverage modeled net of dev notebook scheduling",
        ],
    ),
}


def _csv_startup_aws(start_date: date, days: int) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "BilledCost",
            "EffectiveCost",
            "BillingCurrency",
            "BillingPeriodStart",
            "BillingPeriodEnd",
            "ChargePeriodStart",
            "ChargePeriodEnd",
            "ProviderName",
            "BillingAccountId",
            "SubAccountId",
            "ServiceCategory",
            "ServiceName",
            "ChargeCategory",
            "SkuId",
            "ConsumedQuantity",
            "ConsumedUnit",
            "ResourceId",
            "RegionId",
            "Tags",
            "telemetry_cpu_p95_pct",
            "iops_p95",
        ]
    )
    action_idx = days - 15  # 14 post-action days for Savings Ledger verification
    spike_idx = days - 3
    for i in range(days):
        d = start_date + timedelta(days=i)
        next_d = d + timedelta(days=1)
        bp_s = f"{d.year:04d}-{d.month:02d}-01T00:00:00Z"
        bp_e = (
            f"{d.year + 1:04d}-01-01T00:00:00Z"
            if d.month == 12
            else f"{d.year:04d}-{d.month + 1:02d}-01T00:00:00Z"
        )
        cp_s = f"{d.isoformat()}T00:00:00Z"
        cp_e = f"{next_d.isoformat()}T00:00:00Z"

        # 1. Production EC2 API fleet (spiked sharply on spike_idx)
        prod_cost = "248.000000" if i == spike_idx else "58.000000"
        prod_qty = "192.0" if i == spike_idx else "48.0"
        w.writerow(
            [
                prod_cost,
                prod_cost,
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "AWS",
                "aws-apexpay-root",
                "apexpay-prod",
                "Compute",
                "AmazonEC2",
                "Usage",
                "BoxUsage:m6i.large",
                prod_qty,
                "Hours",
                "i-api-prod-01",
                "us-east-1",
                '{"env":"prod","team":"payments"}',
                "44.5",
                "",
            ]
        )
        # 2. Idle 24/7 Dev EC2 instance (legacy m4 + nonprod + telemetry CPU 3.8%)
        w.writerow(
            [
                "22.000000",
                "22.000000",
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "AWS",
                "aws-apexpay-root",
                "apexpay-dev",
                "Compute",
                "AmazonEC2",
                "Usage",
                "BoxUsage:m4.large",
                "24.0",
                "Hours",
                "i-dev-sandbox-02",
                "us-east-1",
                '{"env":"dev","team":"sandbox"}',
                "3.8",
                "",
            ]
        )
        # 3. EBS gp2 -> gp3 migration verified post action_idx
        ebs_cost = "14.400000" if i > action_idx else "18.000000"
        w.writerow(
            [
                ebs_cost,
                ebs_cost,
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "AWS",
                "aws-apexpay-root",
                "apexpay-prod",
                "Storage",
                "AmazonEBS",
                "Usage",
                "EBS:VolumeUsage.gp2",
                "180.0",
                "GB-Mo",
                "vol-ledger-gp2-01",
                "us-east-1",
                '{"env":"prod"}',
                "",
                "900",
            ]
        )
        # 4. RDS Postgres & NAT Gateway
        w.writerow(
            [
                "28.500000",
                "24.200000",
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "AWS",
                "aws-apexpay-root",
                "apexpay-prod",
                "Databases",
                "AmazonRDS",
                "Usage",
                "InstanceUsage:db.r6g.large",
                "24.0",
                "Hours",
                "db-apexpay-core",
                "us-east-1",
                '{"env":"prod"}',
                "",
                "",
            ]
        )
        w.writerow(
            [
                "6.200000",
                "6.200000",
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "AWS",
                "aws-apexpay-root",
                "apexpay-prod",
                "Networking",
                "AmazonVPC",
                "Usage",
                "NatGateway-Bytes",
                "110.0",
                "GB",
                "nat-core-01",
                "us-east-1",
                '{"env":"prod"}',
                "",
                "",
            ]
        )
    return buf.getvalue().encode("utf-8")


def _csv_enterprise_multicloud(start_date: date, days: int) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "BilledCost",
            "EffectiveCost",
            "BillingCurrency",
            "BillingPeriodStart",
            "BillingPeriodEnd",
            "ChargePeriodStart",
            "ChargePeriodEnd",
            "ProviderName",
            "BillingAccountId",
            "SubAccountId",
            "ServiceCategory",
            "ServiceName",
            "ChargeCategory",
            "SkuId",
            "ConsumedQuantity",
            "ConsumedUnit",
            "ResourceId",
            "RegionId",
            "Tags",
            "telemetry_cpu_p95_pct",
            "iops_p95",
        ]
    )
    action_idx = days - 15
    spike_idx = days - 3
    for i in range(days):
        d = start_date + timedelta(days=i)
        next_d = d + timedelta(days=1)
        bp_s = f"{d.year:04d}-{d.month:02d}-01T00:00:00Z"
        bp_e = (
            f"{d.year + 1:04d}-01-01T00:00:00Z"
            if d.month == 12
            else f"{d.year:04d}-{d.month + 1:02d}-01T00:00:00Z"
        )
        cp_s = f"{d.isoformat()}T00:00:00Z"
        cp_e = f"{next_d.isoformat()}T00:00:00Z"

        # AWS Compute (steady floor + rightsizing candidate)
        w.writerow(
            [
                "260.000000",
                "218.000000",
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "AWS",
                "meridian-aws",
                "retail-core",
                "Compute",
                "AmazonEC2",
                "Usage",
                "BoxUsage:c6i.2xlarge",
                "144.0",
                "Hours",
                "i-checkout-cluster",
                "us-east-1",
                '{"env":"prod","cost_center":"storefront"}',
                "58.0",
                "",
            ]
        )
        w.writerow(
            [
                "64.000000",
                "64.000000",
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "AWS",
                "meridian-aws",
                "retail-staging",
                "Compute",
                "AmazonEC2",
                "Usage",
                "BoxUsage:m4.2xlarge",
                "24.0",
                "Hours",
                "i-staging-erp",
                "us-east-1",
                '{"env":"staging","cost_center":"core"}',
                "13.2",
                "",
            ]
        )
        ebs_cost = "32.000000" if i > action_idx else "40.000000"
        w.writerow(
            [
                ebs_cost,
                ebs_cost,
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "AWS",
                "meridian-aws",
                "retail-core",
                "Storage",
                "AmazonEBS",
                "Usage",
                "EBS:VolumeUsage.gp2",
                "400.0",
                "GB-Mo",
                "vol-erp-data-01",
                "us-east-1",
                '{"env":"prod"}',
                "",
                "1150",
            ]
        )
        # Azure ERP SQL & Compute
        w.writerow(
            [
                "145.000000",
                "132.000000",
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "Azure",
                "meridian-az",
                "sub-erp-prod",
                "Databases",
                "Azure SQL",
                "Usage",
                "SQL-GP-Gen5",
                "72.0",
                "Hours",
                "/subs/erp/sql-main",
                "eastus2",
                '{"env":"prod"}',
                "",
                "",
            ]
        )
        w.writerow(
            [
                "88.000000",
                "88.000000",
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "Azure",
                "meridian-az",
                "sub-staging",
                "Compute",
                "Virtual Machines",
                "Usage",
                "Standard_D8s_v5",
                "48.0",
                "Hours",
                "/subs/erp/vm-batch",
                "eastus2",
                '{"env":"dev"}',
                "4.1",
                "",
            ]
        )
        # GCP BigQuery (spike on spike_idx) + Compute Engine
        bq_cost = "410.000000" if i == spike_idx else "92.000000"
        bq_qty = "82.0" if i == spike_idx else "18.4"
        w.writerow(
            [
                bq_cost,
                bq_cost,
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "GCP",
                "meridian-gcp",
                "proj-analytics",
                "Analytics",
                "BigQuery",
                "Usage",
                "Analysis-TB",
                bq_qty,
                "TB",
                "bq-retail-dw",
                "us",
                '{"env":"prod","team":"analytics"}',
                "",
                "",
            ]
        )
        w.writerow(
            [
                "75.000000",
                "70.000000",
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "GCP",
                "meridian-gcp",
                "proj-data-lake",
                "Compute",
                "Compute Engine",
                "Usage",
                "n2-standard-8",
                "96.0",
                "Hours",
                "gce-etl-workers",
                "us-central1",
                '{"env":"prod"}',
                "48.0",
                "",
            ]
        )
    return buf.getvalue().encode("utf-8")


def _csv_ai_gpu_infra(start_date: date, days: int) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "BilledCost",
            "EffectiveCost",
            "BillingCurrency",
            "BillingPeriodStart",
            "BillingPeriodEnd",
            "ChargePeriodStart",
            "ChargePeriodEnd",
            "ProviderName",
            "BillingAccountId",
            "SubAccountId",
            "ServiceCategory",
            "ServiceName",
            "ChargeCategory",
            "SkuId",
            "ConsumedQuantity",
            "ConsumedUnit",
            "ResourceId",
            "RegionId",
            "Tags",
            "telemetry_cpu_p95_pct",
            "iops_p95",
        ]
    )
    action_idx = days - 15
    spike_idx = days - 2
    for i in range(days):
        d = start_date + timedelta(days=i)
        next_d = d + timedelta(days=1)
        bp_s = f"{d.year:04d}-{d.month:02d}-01T00:00:00Z"
        bp_e = (
            f"{d.year + 1:04d}-01-01T00:00:00Z"
            if d.month == 12
            else f"{d.year:04d}-{d.month + 1:02d}-01T00:00:00Z"
        )
        cp_s = f"{d.isoformat()}T00:00:00Z"
        cp_e = f"{next_d.isoformat()}T00:00:00Z"

        # 1. Production A100 training fleet (bursty + spike)
        train_cost = "940.000000" if i == spike_idx else "420.000000"
        train_qty = "72.0" if i == spike_idx else "24.0"
        w.writerow(
            [
                train_cost,
                train_cost,
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "AWS",
                "synapse-aws",
                "ml-training-prod",
                "Compute",
                "AmazonEC2",
                "Usage",
                "BoxUsage:p4d.24xlarge",
                train_qty,
                "Hours",
                "i-gpu-train-cluster-01",
                "us-west-2",
                '{"env":"prod","workload":"llm-pretrain"}',
                "76.0",
                "",
            ]
        )
        # 2. Idle dev notebook GPU standby (CPU 2.9% + nonprod dev)
        w.writerow(
            [
                "118.000000",
                "118.000000",
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "AWS",
                "synapse-aws",
                "ml-research-dev",
                "Compute",
                "Amazon SageMaker",
                "Usage",
                "ml.g5.4xlarge",
                "24.0",
                "Hours",
                "sm-notebook-idle-gpu",
                "us-west-2",
                '{"env":"dev","team":"research"}',
                "2.9",
                "",
            ]
        )
        # 3. Over-provisioned GCP GPU inference nodes (rightsizable CPU 14.2%)
        w.writerow(
            [
                "210.000000",
                "210.000000",
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "GCP",
                "synapse-gcp",
                "ml-inference",
                "Compute",
                "Compute Engine",
                "Usage",
                "n1-standard-32-l4",
                "96.0",
                "Hours",
                "gce-infer-pool-a",
                "us-central1",
                '{"env":"prod","workload":"inference"}',
                "14.2",
                "",
            ]
        )
        # 4. Checkpoint block storage gp2 -> gp3 verified savings
        chk_cost = "52.000000" if i > action_idx else "65.000000"
        w.writerow(
            [
                chk_cost,
                chk_cost,
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "AWS",
                "synapse-aws",
                "ml-training-prod",
                "Storage",
                "AmazonEBS",
                "Usage",
                "EBS:VolumeUsage.gp2",
                "650.0",
                "GB-Mo",
                "vol-gpu-checkpoints",
                "us-west-2",
                '{"env":"prod"}',
                "",
                "1400",
            ]
        )
        # 5. Volatile Vertex AI evaluation bursts
        ev_cost = "195.000000" if i % 7 == 0 else "22.000000"
        w.writerow(
            [
                ev_cost,
                ev_cost,
                "USD",
                bp_s,
                bp_e,
                cp_s,
                cp_e,
                "GCP",
                "synapse-gcp",
                "ml-eval",
                "AI and Machine Learning",
                "Vertex AI",
                "Usage",
                "Custom-Eval-GPU",
                "12.0",
                "Hours",
                "vertex-eval-batch",
                "us-central1",
                '{"env":"prod"}',
                "",
                "",
            ]
        )
    return buf.getvalue().encode("utf-8")


async def list_seeded_demo_workspaces(session: AsyncSession) -> list[DemoWorkspaceProfileOut]:
    rows = (await session.execute(text("SELECT * FROM demo_list_workspaces()"))).mappings().all()
    out: list[DemoWorkspaceProfileOut] = []
    for r in rows:
        key = str(r["demo_profile_key"])
        if key not in DEMO_CATALOG:
            continue
        spec = DEMO_CATALOG[key]  # type: ignore[index]
        out.append(
            DemoWorkspaceProfileOut(
                profile_key=spec.profile_key,
                organization_id=r["organization_id"],
                organization_name=str(r["organization_name"]),
                scale_tier=str(r["scale_tier"]),
                reporting_currency=str(r["reporting_currency"]).strip(),
                providers=spec.providers,
                headline=spec.headline,
                description=spec.description,
                highlights=spec.highlights,
            )
        )
    return out


async def _seed_single_workspace(
    session: AsyncSession,
    *,
    demo_user: User,
    viewer_role_id: uuid.UUID,
    spec: DemoCatalogSpec,
    csv_bytes: bytes,
    budget_limit: Decimal,
    scenario_name: str,
) -> uuid.UUID:
    existing = (
        await session.execute(
            text(
                "SELECT organization_id FROM demo_list_workspaces() WHERE demo_profile_key = :pkey"
            ),
            {"pkey": spec.profile_key},
        )
    ).first()
    if existing is not None:
        return uuid.UUID(str(existing[0]))

    org_id = uuid.uuid4()
    await set_tenant_context(session, org_id)

    org = await org_repo.create_organization(
        session,
        organization_id=org_id,
        name=spec.organization_name,
        slug=spec.slug,
        reporting_currency=spec.reporting_currency,
        scale_tier=spec.scale_tier,
    )
    org.is_demo = True
    org.demo_profile_key = spec.profile_key
    await session.flush()

    await org_repo.create_membership(
        session,
        organization_id=org_id,
        user_id=demo_user.id,
        role_id=viewer_role_id,
    )

    if spec.profile_key == "enterprise-multicloud":
        cc_core = CostCenter(
            organization_id=org_id,
            name="Core Platform",
            code="CC-CORE",
            description="Production compute and database workloads across AWS and Azure.",
        )
        cc_data = CostCenter(
            organization_id=org_id,
            name="Data & ML Analytics",
            code="CC-DATA",
            description="GCP BigQuery warehouse and ETL clusters.",
        )
        session.add_all([cc_core, cc_data])
        await session.flush()
        session.add_all(
            [
                CostCenterRule(
                    organization_id=org_id,
                    cost_center_id=cc_core.id,
                    priority=10,
                    match_logic={"provider_key": "azure"},
                ),
                CostCenterRule(
                    organization_id=org_id,
                    cost_center_id=cc_data.id,
                    priority=20,
                    match_logic={"provider_key": "gcp"},
                ),
            ]
        )
        await session.flush()

    storage = get_storage_backend()
    storage.ensure_bucket_exists()
    job_id = uuid.uuid4()
    end_d = date.today() - timedelta(days=1)
    start_d = end_d - timedelta(days=44)

    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path = Path(tmpdir) / f"{spec.profile_key}.csv"
        csv_path.write_bytes(csv_bytes)
        staging_key = storage.build_staging_key(org_id, uuid.uuid4(), f"{spec.profile_key}.csv")
        storage.upload_from_path(csv_path, staging_key)

        await session.execute(
            text(
                """
                INSERT INTO billing_import_jobs (
                    id, organization_id, provider_key, billing_period_start,
                    billing_period_end, period_status, snapshot_version, status
                ) VALUES (
                    :jid, :org_id, 'multi_cloud', :bp_start, :bp_end, 'open', 1, 'queued'
                )
                """
            ),
            {
                "jid": job_id,
                "org_id": org_id,
                "bp_start": start_d.replace(day=1),
                "bp_end": (end_d.replace(day=1) + timedelta(days=32)).replace(day=1),
            },
        )
        await session.commit()

    # Run ingestion, intelligence, forecasting, budgets, optimization & ledger cleanly under RLS
    seed_tenant = TenantContext(
        user=demo_user,
        organization_id=org_id,
        role_name="owner",
        permissions=frozenset({"org:read", "analytics:read", "budgets:write", "waste:triage"}),
        ip_address=None,
        user_agent="cloudpulse-demo-seeder",
        is_demo=False,
    )

    async with AsyncSessionFactory() as pipe_sess:
        await set_tenant_context(pipe_sess, org_id)
        job = await run_ingestion_job(
            pipe_sess,
            organization_id=org_id,
            job_id=job_id,
            staging_key=staging_key,
            original_filename=f"{spec.profile_key}.csv",
            provider_hint="auto",
            storage=storage,
            uploaded_by=demo_user.id,
        )
        logger.info("demo_workspace_ingested", profile=spec.profile_key, rows=job.rows_inserted)

    async with AsyncSessionFactory() as intel_sess:
        await set_tenant_context(intel_sess, org_id)
        await intelligence_service.evaluate_anomalies(
            intel_sess, seed_tenant, cost_metric="effective"
        )

    async with AsyncSessionFactory() as fc_sess:
        await set_tenant_context(fc_sess, org_id)
        await forecasting_service.generate_forecast(
            fc_sess,
            seed_tenant,
            GenerateForecastRequest(
                scope_type="organization",
                scope_ref="all",
                cost_metric="effective",
                granularity="daily",
                horizon_days=30,
            ),
        )

    async with AsyncSessionFactory() as bd_sess:
        await set_tenant_context(bd_sess, org_id)
        await forecasting_service.create_budget(
            bd_sess,
            seed_tenant,
            CreateBudgetRequest(
                name=f"{spec.organization_name.split(' (')[0]} Monthly Budget",
                scope_type="organization",
                scope_ref="all",
                period_type="monthly",
                cost_metric="effective",
                amount_limit=budget_limit,
                alert_thresholds=[80, 100],
            ),
        )

    async with AsyncSessionFactory() as bde_sess:
        await set_tenant_context(bde_sess, org_id)
        await forecasting_service.evaluate_all_budgets(bde_sess, seed_tenant, as_of_date=end_d)

    async with AsyncSessionFactory() as opt_sess:
        await set_tenant_context(opt_sess, org_id)
        eval_res = await optimization_service.evaluate_recommendations(opt_sess, seed_tenant)

    gp2_item = next(
        (x for x in eval_res.items if x.recommendation_type == "STORAGE_TIER_UPGRADE"),
        None,
    )
    action_dt = datetime.combine(end_d - timedelta(days=14), datetime.min.time(), tzinfo=UTC)

    async with AsyncSessionFactory() as sim_sess:
        await set_tenant_context(sim_sess, org_id)
        await optimization_service.save_scenario(
            sim_sess,
            seed_tenant,
            SimulateScenarioRequest(
                name=scenario_name,
                description="Synthetic FinOps optimization scenario benchmark",
                base_period_days=30,
                selected_rec_ids=[gp2_item.id] if gp2_item else [],
                rightsizing_adoption_pct=Decimal("25"),
                nonprod_schedule_reduction_pct=Decimal("50"),
                commitment_coverage_pct=Decimal("40"),
                commitment_term="1yr_no_upfront",
            ),
        )

    if gp2_item is not None:
        async with AsyncSessionFactory() as impl_sess:
            await set_tenant_context(impl_sess, org_id)
            await optimization_service.transition_recommendation_lifecycle(
                impl_sess,
                seed_tenant,
                gp2_item.id,
                RecommendationLifecycleRequest(status="implemented", implemented_at=action_dt),
            )

    second_item = next(
        (
            x
            for x in eval_res.items
            if x.impact_calculable and (gp2_item is None or x.id != gp2_item.id)
        ),
        None,
    )
    if second_item is not None:
        async with AsyncSessionFactory() as acc_sess:
            await set_tenant_context(acc_sess, org_id)
            await optimization_service.transition_recommendation_lifecycle(
                acc_sess,
                seed_tenant,
                second_item.id,
                RecommendationLifecycleRequest(status="accepted"),
            )

    return org_id


async def ensure_demo_workspaces_seeded(session: AsyncSession) -> list[DemoWorkspaceProfileOut]:
    """Idempotently ensure all 3 synthetic demo workspaces & read-only visitor exist."""
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('cp_demo_seed_v1'))"))

    demo_user = (
        await session.execute(select(User).where(User.is_demo_user.is_(True)))
    ).scalar_one_or_none()
    if demo_user is not None and demo_user.email != DEMO_VISITOR_EMAIL:
        demo_user.email = DEMO_VISITOR_EMAIL
        await session.flush()

    existing = await list_seeded_demo_workspaces(session)
    if len(existing) == 3 and demo_user is not None:
        await session.commit()
        return existing

    viewer_role = await auth_repo.get_role_by_name(session, "viewer")
    if viewer_role is None:
        raise RuntimeError("System role 'viewer' is missing; cannot seed demo workspaces")

    if demo_user is None:
        demo_user = User(
            email=DEMO_VISITOR_EMAIL,
            password_hash=hash_password(secrets.token_urlsafe(32)),
            full_name="Explore Demo Visitor",
            is_active=True,
            is_demo_user=True,
        )
        session.add(demo_user)
        await session.flush()

    end_d = date.today() - timedelta(days=1)
    start_d = end_d - timedelta(days=44)

    await _seed_single_workspace(
        session,
        demo_user=demo_user,
        viewer_role_id=viewer_role.id,
        spec=DEMO_CATALOG["startup-aws"],
        csv_bytes=_csv_startup_aws(start_d, 45),
        budget_limit=Decimal("4200.000000"),
        scenario_name="Startup AWS gp3 + Dev Off-Hours Plan",
    )
    await _seed_single_workspace(
        session,
        demo_user=demo_user,
        viewer_role_id=viewer_role.id,
        spec=DEMO_CATALOG["enterprise-multicloud"],
        csv_bytes=_csv_enterprise_multicloud(start_d, 45),
        budget_limit=Decimal("19500.000000"),
        scenario_name="Enterprise Multi-Cloud 40% Commitment + Staging Park",
    )
    await _seed_single_workspace(
        session,
        demo_user=demo_user,
        viewer_role_id=viewer_role.id,
        spec=DEMO_CATALOG["ai-gpu-infra"],
        csv_bytes=_csv_ai_gpu_infra(start_d, 45),
        budget_limit=Decimal("24000.000000"),
        scenario_name="AI Cluster Inference Rightsizing + Notebook Scheduling",
    )
    await session.commit()

    async with AsyncSessionFactory() as check_sess:
        return await list_seeded_demo_workspaces(check_sess)


async def _cli_main() -> None:
    async with AsyncSessionFactory() as sess:
        profiles = await ensure_demo_workspaces_seeded(sess)
        logger.info("demo_workspaces_ready", count=len(profiles))


if __name__ == "__main__":
    asyncio.run(_cli_main())
