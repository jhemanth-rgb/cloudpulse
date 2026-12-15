from collections.abc import AsyncIterator

from redis.asyncio import Redis

from app.core.config import get_settings

_redis_client: Redis | None = None


def get_redis_client() -> Redis:
    """Return shared async Redis client with socket timeouts for reliability."""
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        _redis_client = Redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=5,
            health_check_interval=30,
        )
    return _redis_client


async def close_redis_client() -> None:
    """Close shared Redis client cleanly during shutdown."""
    global _redis_client
    if _redis_client is not None:
        close_fn = getattr(_redis_client, "aclose", _redis_client.close)
        await close_fn()
        _redis_client = None


async def check_redis_ready() -> bool:
    """Verify Redis connectivity for readiness probes."""
    client = get_redis_client()
    pong = await client.ping()
    return bool(pong)


async def get_redis() -> AsyncIterator[Redis]:
    """FastAPI dependency returning async Redis client."""
    yield get_redis_client()
