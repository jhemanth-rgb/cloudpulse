from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.database import engine
from app.core.redis import close_redis_client, get_redis_client
from app.main import app


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    """Provide an AsyncClient wired to the FastAPI app with clean engine/redis lifecycle."""
    redis = get_redis_client()
    keys = [k async for k in redis.scan_iter(match="cp:v1:rate:*")]
    if keys:
        await redis.delete(*keys)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
    await close_redis_client()
    await engine.dispose()
