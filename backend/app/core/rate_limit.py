import ipaddress

from fastapi import Request, status
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.core.redis import classify_redis_error

logger = get_logger("cloudpulse.rate_limit")


def extract_client_ip(request: Request) -> str:
    """Resolve client IP safely from direct peer or trusted proxy hops."""
    hops = get_settings().trusted_proxy_hops
    if hops > 0:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            valid_ips: list[str] = []
            for raw in forwarded.split(","):
                candidate = raw.strip()
                try:
                    ipaddress.ip_address(candidate)
                    valid_ips.append(candidate)
                except ValueError:
                    continue
            if valid_ips:
                return valid_ips[-min(hops, len(valid_ips))]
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
        logger.warning(
            "rate_limit_redis_unavailable",
            key=key,
            reason=classify_redis_error(exc),
            error_type=type(exc).__name__,
        )
        return

    if count > limit:
        raise AppError(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="RATE_LIMITED",
            message=message,
            details={"retry_after_seconds": window_seconds},
        )
