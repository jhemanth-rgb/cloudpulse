import asyncio
import threading
from collections.abc import AsyncIterator
from weakref import WeakKeyDictionary

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings

_redis_client: Redis | None = None
_loop_clients: WeakKeyDictionary[asyncio.AbstractEventLoop, Redis] = WeakKeyDictionary()
_client_lock = threading.Lock()


def classify_redis_error(exc: RedisError) -> str:
    """Return a sanitized, credential-free error category for structured logs."""
    msg = str(exc).lower()
    if "max requests limit exceeded" in msg or "quota" in msg or "rate limit" in msg:
        return "quota_exceeded"
    if "timeout" in msg or "timed out" in msg:
        return "timeout"
    return "connection_error"


def _build_redis_client() -> Redis:
    settings = get_settings()
    return Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
        health_check_interval=settings.effective_redis_health_check_interval,
    )


def get_redis_client() -> Redis:
    """Return an async Redis client bound safely to the active event loop."""
    global _redis_client
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        if _redis_client is None:
            _redis_client = _build_redis_client()
        return _redis_client

    with _client_lock:
        client = _loop_clients.get(loop)
        if client is None:
            client = _build_redis_client()
            _loop_clients[loop] = client
        _redis_client = client
        return client


async def close_redis_client() -> None:
    """Close Redis clients cleanly for the active event loop during shutdown."""
    global _redis_client
    clients_to_close: list[Redis] = []
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    with _client_lock:
        if loop is not None:
            loop_client = _loop_clients.pop(loop, None)
            if loop_client is not None:
                clients_to_close.append(loop_client)
        if _redis_client is not None and _redis_client not in clients_to_close:
            clients_to_close.append(_redis_client)
        _redis_client = None

    for client in clients_to_close:
        close_fn = getattr(client, "aclose", None) or getattr(client, "close", None)
        if close_fn is not None:
            await close_fn()


async def check_redis_ready() -> bool:
    """Verify Redis connectivity for readiness probes."""
    client = get_redis_client()
    pong = await client.ping()
    return bool(pong)


async def get_redis() -> AsyncIterator[Redis]:
    """FastAPI dependency returning active-loop async Redis client."""
    yield get_redis_client()
