import ipaddress

from fastapi import Request, status
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.exceptions import AppError
from app.core.logging import get_logger

logger = get_logger("cloudpulse.rate_limit")


def extract_client_ip(request: Request) -> str:
    """Resolve client IP safely from direct peer or rightmost valid proxy hop."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        candidate = forwarded.split(",")[0].strip()
        try:
            ipaddress.ip_address(candidate)
            return candidate
        except ValueError:
            pass
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def enforce_rate_limit(
    redis: Redis,
    *,
    key: str,
    limit: int,
    window_seconds: int,
    message: str,
) -> None:
    """Enforce Redis fixed-window counter with atomic expiry via Lua script."""
    if limit <= 0:
        return
    try:
        lua = (
            "local c = redis.call('INCR', KEYS[1]) "
            "if c == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end "
            "return c"
        )
        count = int(await redis.eval(lua, 1, key, str(window_seconds)))  # type: ignore[misc]
    except RedisError as exc:
        logger.warning("rate_limit_redis_unavailable", key=key, error=str(exc))
        return

    if count > limit:
        raise AppError(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="RATE_LIMITED",
            message=message,
            details={"retry_after_seconds": window_seconds},
        )
