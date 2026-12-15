import pytest
from httpx import AsyncClient

from app.worker.main import ping_task


@pytest.mark.asyncio
async def test_liveness_endpoint(client: AsyncClient) -> None:
    resp = await client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["service"] == "CLOUDPULSE API"


@pytest.mark.asyncio
async def test_readiness_endpoint_postgres_and_redis(client: AsyncClient) -> None:
    resp = await client.get("/ready")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ready"
    assert data["checks"]["postgres"] == "ok"
    assert data["checks"]["redis"] == "ok"


@pytest.mark.asyncio
async def test_arq_worker_ping_task() -> None:
    result = await ping_task({}, message="stage3-check")
    assert result["message"] == "stage3-check"
    assert result["postgres_ok"] is True
