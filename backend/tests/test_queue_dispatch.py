"""Priority 2 tests: provider-independent queue dispatchers (ARQ & Vercel Queues)."""

from __future__ import annotations

import tempfile
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import text
from vercel.queue import (
    DuplicateIdempotencyKeyError,
    Message,
    MessageMetadata,
    QueueError,
    RetryAfter,
    get_subscriptions,
)

from app.core.config import get_settings
from app.core.database import AsyncSessionFactory, set_tenant_context
from app.core.storage import get_storage_backend
from app.modules.ingestion import dispatcher as dispatcher_mod
from app.modules.ingestion import queue_contract as contract_mod
from app.modules.ingestion.dispatcher import (
    ArqIngestionDispatcher,
    QueueDispatchError,
    VercelQueueIngestionDispatcher,
    get_ingestion_dispatcher,
)
from app.modules.ingestion.models import BillingImportJob
from app.modules.ingestion.queue_contract import BillingImportDispatchPayload
from app.worker import vercel_subscriber as vq_sub


def _sample_focus_csv() -> bytes:
    return (
        b"BillingCurrency,BillingPeriodStart,BillingPeriodEnd,"
        b"ChargePeriodStart,ChargePeriodEnd,ProviderName,ServiceName,"
        b"BillingAccountId,SubAccountId,BilledCost,EffectiveCost\n"
        b"USD,2026-02-01T00:00:00Z,2026-03-01T00:00:00Z,"
        b"2026-02-10T00:00:00Z,2026-02-11T00:00:00Z,AWS,AmazonEC2,"
        b"111122223333,444455556666,25.000000,20.000000\n"
    )


def _make_message(payload: dict[str, Any], *, delivery_count: int = 1) -> Message[dict[str, Any]]:
    return Message(
        payload=payload,
        metadata=MessageMetadata(
            message_id="msg-test-001",  # type: ignore[arg-type]
            delivery_count=delivery_count,
            created_at=datetime.now(UTC),
            topic="billing-imports",
            consumer_group="billing-imports-worker",  # type: ignore[arg-type]
        ),
    )


def test_payload_validation_rejects_cross_tenant_traversal_and_bad_extensions() -> None:
    org_a = uuid.uuid4()
    org_b = uuid.uuid4()
    job_id = uuid.uuid4()

    valid = BillingImportDispatchPayload(
        organization_id=org_a,
        job_id=job_id,
        staging_key=f"orgs/{org_a}/staging/{uuid.uuid4()}/cur.csv",
        original_filename="cur.csv",
        provider_hint="aws",
    )
    assert valid.original_filename == "cur.csv"

    with pytest.raises(ValidationError):
        BillingImportDispatchPayload(
            organization_id=org_a,
            job_id=job_id,
            staging_key=f"orgs/{org_b}/staging/{uuid.uuid4()}/cur.csv",
            original_filename="cur.csv",
        )

    with pytest.raises(ValidationError):
        BillingImportDispatchPayload(
            organization_id=org_a,
            job_id=job_id,
            staging_key=f"orgs/{org_a}/staging/../secret.csv",
            original_filename="cur.csv",
        )

    with pytest.raises(ValidationError):
        BillingImportDispatchPayload(
            organization_id=org_a,
            job_id=job_id,
            staging_key=f"orgs/{org_a}/staging/{uuid.uuid4()}/malware.exe",
            original_filename="malware.exe",
        )

    with pytest.raises(ValidationError):
        BillingImportDispatchPayload(
            organization_id=org_a,
            job_id=job_id,
            staging_key=f"orgs/{org_a}/staging/{uuid.uuid4()}/cur.csv",
            original_filename="cur.csv",
            provider_hint="unknown_cloud",  # type: ignore[arg-type]
        )


def test_dispatcher_selection_and_vercel_subscription_registered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert isinstance(get_ingestion_dispatcher(), ArqIngestionDispatcher)

    fake_vq = get_settings().model_copy(update={"job_runner_mode": "vercel_queue"})
    monkeypatch.setattr(dispatcher_mod, "get_settings", lambda: fake_vq)
    assert isinstance(get_ingestion_dispatcher(), VercelQueueIngestionDispatcher)

    subs = get_subscriptions()
    assert any(s.topic == "billing-imports" for s in subs)


@pytest.mark.asyncio
async def test_arq_and_vercel_queue_dispatch_idempotency_and_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org_id = uuid.uuid4()
    job_id = uuid.uuid4()
    payload = BillingImportDispatchPayload(
        organization_id=org_id,
        job_id=job_id,
        staging_key=f"orgs/{org_id}/staging/{uuid.uuid4()}/billing.csv",
        original_filename="billing.csv",
        provider_hint="focus",
    )

    # 1. ARQ dispatch preserves idempotent _job_id & cleanly closes via aclose
    captured_arq: dict[str, Any] = {}

    class _FakeArqPool:
        async def enqueue_job(self, fn_name: str, *args: Any, **kwargs: Any) -> Any:
            captured_arq["fn"] = fn_name
            captured_arq["args"] = args
            captured_arq["kwargs"] = kwargs
            return type("JobRef", (), {"job_id": kwargs.get("_job_id")})()

        async def aclose(self) -> None:
            captured_arq["closed"] = True

    async def _fake_create_pool(_settings: Any) -> _FakeArqPool:
        return _FakeArqPool()

    monkeypatch.setattr(dispatcher_mod, "create_pool", _fake_create_pool)
    arq_id = await ArqIngestionDispatcher().dispatch_billing_import(payload)
    assert arq_id == f"billing-import:{job_id}"
    assert captured_arq["fn"] == "process_billing_import"
    assert captured_arq["kwargs"]["_job_id"] == f"billing-import:{job_id}"
    assert captured_arq["closed"] is True

    # 2. Vercel Queues dispatch sends payload with idempotency_key + org header
    captured_vq: dict[str, Any] = {}

    async def _fake_send(topic: str, body: Any, **kwargs: Any) -> str:
        captured_vq["topic"] = topic
        captured_vq["body"] = body
        captured_vq["kwargs"] = kwargs
        return "msg-vq-123"

    monkeypatch.setattr(dispatcher_mod, "vercel_queue_send", _fake_send)
    vq_id = await VercelQueueIngestionDispatcher().dispatch_billing_import(payload)
    assert vq_id == "msg-vq-123"
    assert captured_vq["topic"] == "billing-imports"
    assert captured_vq["kwargs"]["idempotency_key"] == f"billing-import:{job_id}"
    assert captured_vq["kwargs"]["headers"]["x-organization-id"] == str(org_id)

    # DuplicateIdempotencyKeyError is treated as idempotent success
    async def _dup_send(topic: str, body: Any, **kwargs: Any) -> str:
        raise DuplicateIdempotencyKeyError("already sent")

    monkeypatch.setattr(dispatcher_mod, "vercel_queue_send", _dup_send)
    dup_id = await VercelQueueIngestionDispatcher().dispatch_billing_import(payload)
    assert dup_id == f"billing-import:{job_id}"

    # QueueError maps to QueueDispatchError
    async def _err_send(topic: str, body: Any, **kwargs: Any) -> str:
        raise QueueError("upstream unavailable")

    monkeypatch.setattr(dispatcher_mod, "vercel_queue_send", _err_send)
    with pytest.raises(QueueDispatchError):
        await VercelQueueIngestionDispatcher().dispatch_billing_import(payload)


@pytest.mark.asyncio
async def test_vercel_subscriber_executes_shared_ingestion_idempotently_and_isolates_tenants(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    suf = uuid.uuid4().hex[:8]
    reg_a = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"vq-a-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "VQ Org A",
            "organization_name": f"VQ OrgA {suf}",
        },
    )
    reg_b = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"vq-b-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "VQ Org B",
            "organization_name": f"VQ OrgB {suf}",
        },
    )
    assert reg_a.status_code == 201 and reg_b.status_code == 201
    token_a = reg_a.json()["access_token"]
    org_a = uuid.UUID(reg_a.json()["active_organization_id"])
    org_b = uuid.UUID(reg_b.json()["active_organization_id"])
    user_a = uuid.UUID(reg_a.json()["user"]["id"])

    storage = get_storage_backend()
    storage.ensure_bucket_exists()
    upload_id = uuid.uuid4()
    staging_key = storage.build_staging_key(org_a, upload_id, "focus_vq.csv")

    with tempfile.NamedTemporaryFile(mode="wb", suffix=".csv") as tmp:
        tmp.write(_sample_focus_csv())
        tmp.flush()
        storage.upload_from_path(Path(tmp.name), staging_key, content_type="text/csv")

    # Switch dispatcher to vercel_queue and simulate /ingestion/uploads/complete
    fake_vq = get_settings().model_copy(update={"job_runner_mode": "vercel_queue"})
    monkeypatch.setattr(dispatcher_mod, "get_settings", lambda: fake_vq)

    dispatched: list[dict[str, Any]] = []

    async def _capture_send(topic: str, body: Any, **kwargs: Any) -> str:
        dispatched.append({"topic": topic, "body": body, "kwargs": kwargs})
        return "msg-live-001"

    monkeypatch.setattr(dispatcher_mod, "vercel_queue_send", _capture_send)

    complete = await client.post(
        "/api/v1/ingestion/uploads/complete",
        headers={"Authorization": f"Bearer {token_a}"},
        json={
            "upload_id": str(upload_id),
            "storage_key": staging_key,
            "original_filename": "focus_vq.csv",
            "provider_hint": "focus",
            "period_status": "open",
        },
    )
    assert complete.status_code == 202
    job_id = uuid.UUID(complete.json()["id"])
    assert len(dispatched) == 1

    # Invalid / cross-tenant messages pushed to subscriber must drop safely without retrying
    bad_msg = _make_message(
        {
            "organization_id": str(org_a),
            "job_id": str(job_id),
            "staging_key": f"orgs/{org_b}/staging/{upload_id}/focus_vq.csv",
            "original_filename": "focus_vq.csv",
        }
    )
    await vq_sub.handle_vercel_billing_import(bad_msg)

    # Cross-tenant job_id lookup (org_b referencing org_a's job_id) must be blocked by RLS
    wrong_org_key = storage.build_staging_key(org_b, uuid.uuid4(), "focus_vq.csv")
    cross_tenant_msg = _make_message(
        {
            "organization_id": str(org_b),
            "job_id": str(job_id),
            "staging_key": wrong_org_key,
            "original_filename": "focus_vq.csv",
        }
    )
    await vq_sub.handle_vercel_billing_import(cross_tenant_msg)

    # Execute real ingestion via Vercel subscriber with Redis disabled (Redis-independent)
    import app.modules.ingestion.pipeline as pipeline_mod

    monkeypatch.setattr(
        pipeline_mod,
        "get_redis_client",
        lambda: (_ for _ in ()).throw(RuntimeError("Redis unavailable")),
    )
    valid_msg = _make_message(dispatched[0]["body"], delivery_count=1)
    await vq_sub.handle_vercel_billing_import(valid_msg)

    # Verify DB persistence & Decimal total under RLS
    async with AsyncSessionFactory() as s:
        await set_tenant_context(s, org_a)
        job_row = await s.get(BillingImportJob, job_id)
        assert job_row is not None
        assert job_row.status == "completed"
        assert job_row.rows_inserted == 1
        assert job_row.total_billed_cost == Decimal("25.000000")

        # Duplicate redelivery must remain idempotent with exact same row count
        dup_msg = _make_message(dispatched[0]["body"], delivery_count=2)
        await vq_sub.handle_vercel_billing_import(dup_msg)
        cnt = (
            await s.execute(
                text("SELECT COUNT(*) FROM canonical_cost_records WHERE organization_id = :oid"),
                {"oid": str(org_a)},
            )
        ).scalar_one()
        assert cnt == 1

    # Verify retry behavior (RetryAfter) & terminal failure boundary
    async def _transient_fail(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("transient storage timeout")

    monkeypatch.setattr(contract_mod, "run_ingestion_job", _transient_fail)
    retry_msg = _make_message(
        {
            "organization_id": str(org_a),
            "job_id": str(uuid.uuid4()),
            "staging_key": f"orgs/{org_a}/staging/{uuid.uuid4()}/retry.csv",
            "original_filename": "retry.csv",
            "provider_hint": "focus",
            "uploaded_by": str(user_a),
        },
        delivery_count=1,
    )
    with pytest.raises(RetryAfter) as retry_exc:
        await vq_sub.handle_vercel_billing_import(retry_msg)
    assert retry_exc.value.timeout_seconds == 30

    # Final attempt (delivery_count == max_attempts=3) terminates without infinite RetryAfter
    terminal_msg = _make_message(retry_msg.payload, delivery_count=3)
    await vq_sub.handle_vercel_billing_import(terminal_msg)

    # Permanent UploadValidationError drops cleanly without RetryAfter
    from app.modules.ingestion.validator import UploadValidationError

    async def _perm_fail(*args: Any, **kwargs: Any) -> Any:
        raise UploadValidationError("BAD_MAGIC", "Corrupt file header")

    monkeypatch.setattr(contract_mod, "run_ingestion_job", _perm_fail)
    await vq_sub.handle_vercel_billing_import(retry_msg)

    # Failed queue dispatch in /uploads/complete returns 503 and marks DB job failed
    async def _fail_dispatch(self: Any, payload: Any) -> str | None:
        raise QueueDispatchError("Vercel queue unreachable")

    monkeypatch.setattr(VercelQueueIngestionDispatcher, "dispatch_billing_import", _fail_dispatch)
    fail_uid = uuid.uuid4()
    fail_key = storage.build_staging_key(org_a, fail_uid, "fail_vq.csv")
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".csv") as tmp2:
        tmp2.write(_sample_focus_csv())
        tmp2.flush()
        storage.upload_from_path(Path(tmp2.name), fail_key, content_type="text/csv")

    fail_resp = await client.post(
        "/api/v1/ingestion/uploads/complete",
        headers={"Authorization": f"Bearer {token_a}"},
        json={
            "upload_id": str(fail_uid),
            "storage_key": fail_key,
            "original_filename": "fail_vq.csv",
            "provider_hint": "focus",
            "period_status": "open",
        },
    )
    assert fail_resp.status_code == 503
    assert fail_resp.json()["error"]["code"] == "QUEUE_UNAVAILABLE"

    # Confirm latest job row for fail_key/org_a recorded failed state cleanly
    async with AsyncSessionFactory() as s:
        await set_tenant_context(s, org_a)
        latest_status = (
            await s.execute(
                text(
                    "SELECT status FROM billing_import_jobs "
                    "WHERE organization_id = :oid ORDER BY created_at DESC LIMIT 1"
                ),
                {"oid": str(org_a)},
            )
        ).scalar_one()
        assert latest_status == "failed"
