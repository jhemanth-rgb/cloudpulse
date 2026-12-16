"""Priority 1 tests: fail-closed Redis JTI revocation handling & resilience."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
import structlog.testing
from httpx import AsyncClient
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import ResponseError
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.core.redis import get_redis_client
from app.core.security import create_access_token


class _FailingRedisProxy:
    """Wrap real async Redis while injecting targeted failures on GET or SETEX."""

    def __init__(
        self,
        delegate: Any,
        *,
        get_exc: Exception | None = None,
        setex_exc: Exception | None = None,
        eval_exc: Exception | None = None,
    ) -> None:
        self._delegate = delegate
        self._get_exc = get_exc
        self._setex_exc = setex_exc
        self._eval_exc = eval_exc

    async def get(self, key: str) -> Any:
        if self._get_exc is not None:
            raise self._get_exc
        return await self._delegate.get(key)

    async def setex(self, key: str, time_s: int, value: str) -> Any:
        if self._setex_exc is not None:
            raise self._setex_exc
        return await self._delegate.setex(key, time_s, value)

    async def eval(self, script: str, numkeys: int, *keys_and_args: Any) -> Any:
        if self._eval_exc is not None:
            raise self._eval_exc
        return await self._delegate.eval(script, numkeys, *keys_and_args)

    def __getattr__(self, item: str) -> Any:
        return getattr(self._delegate, item)


@pytest.mark.asyncio
async def test_auth_fails_closed_on_redis_outage_and_quota_exhaustion_with_recovery(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    suf = uuid.uuid4().hex[:8]
    email = f"redis-auth-{suf}@example.com"
    password = "StrongPassword!2026"

    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": "Redis Resilience Tester",
            "organization_name": f"ResilienceOrg {suf}",
        },
    )
    assert reg.status_code == 201
    access_token = reg.json()["access_token"]
    refresh_token = reg.json()["refresh_token"]
    user_id = uuid.UUID(reg.json()["user"]["id"])

    real_redis = get_redis_client()
    import app.core.redis as redis_mod

    # Baseline works normally
    ok_me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"})
    assert ok_me.status_code == 200

    # 1. Connection failure with embedded fake secret must fail closed (503) & redact logs
    failing_conn = _FailingRedisProxy(
        real_redis,
        get_exc=RedisConnectionError("redis://:super-secret-redis-pw@10.0.0.9:6379 refused"),
        eval_exc=RedisConnectionError("redis://:super-secret-redis-pw@10.0.0.9:6379 refused"),
    )
    monkeypatch.setattr(redis_mod, "get_redis_client", lambda: failing_conn)

    with structlog.testing.capture_logs() as captured:
        resp_me = await client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"}
        )
        resp_org = await client.get(
            "/api/v1/organizations", headers={"Authorization": f"Bearer {access_token}"}
        )
    assert resp_me.status_code == 503
    assert resp_me.json()["error"]["code"] == "AUTH_REVOCATION_UNAVAILABLE"
    assert resp_org.status_code == 503

    rev_logs = [e for e in captured if e.get("event") == "auth_revocation_check_unavailable"]
    assert rev_logs
    assert rev_logs[0]["reason"] == "connection_error"
    assert "super-secret-redis-pw" not in str(rev_logs)
    assert access_token not in str(rev_logs)

    # Invalid, missing, and expired tokens still yield 401 even while Redis is unavailable
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    assert (
        await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    ).status_code == 401
    expired_tok, _, _ = create_access_token(
        user_id=user_id, email=email, expires_delta=timedelta(seconds=-30)
    )
    assert (
        await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_tok}"})
    ).status_code == 401

    # Rate-limiter preserves existing fail-open policy during Redis outage
    login_outage = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert login_outage.status_code == 200

    # 2. Upstash monthly command quota exhaustion fails closed with 503 & quota_exceeded reason
    quota_proxy = _FailingRedisProxy(
        real_redis, get_exc=ResponseError("ERR max requests limit exceeded")
    )
    monkeypatch.setattr(redis_mod, "get_redis_client", lambda: quota_proxy)
    with structlog.testing.capture_logs() as quota_logs:
        quota_resp = await client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"}
        )
    assert quota_resp.status_code == 503
    assert quota_resp.json()["error"]["code"] == "AUTH_REVOCATION_UNAVAILABLE"
    assert any(
        e.get("event") == "auth_revocation_check_unavailable"
        and e.get("reason") == "quota_exceeded"
        for e in quota_logs
    )

    # 3. Redis timeout also fails closed cleanly (503)
    timeout_proxy = _FailingRedisProxy(real_redis, get_exc=RedisTimeoutError("timed out"))
    monkeypatch.setattr(redis_mod, "get_redis_client", lambda: timeout_proxy)
    assert (
        await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"})
    ).status_code == 503

    # 4. Demo session tokens must NOT bypass Redis revocation check during outage
    monkeypatch.setattr(redis_mod, "get_redis_client", lambda: real_redis)
    demo_sess = await client.post("/api/v1/demo/session", json={"workspace_key": "startup-aws"})
    assert demo_sess.status_code == 200
    demo_token = demo_sess.json()["access_token"]

    monkeypatch.setattr(redis_mod, "get_redis_client", lambda: quota_proxy)
    demo_blocked = await client.get(
        "/api/v1/analytics/summary",
        headers={"Authorization": f"Bearer {demo_token}"},
    )
    assert demo_blocked.status_code == 503

    # 5. Recovery restores normal access immediately
    monkeypatch.setattr(redis_mod, "get_redis_client", lambda: real_redis)
    recovered = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"}
    )
    assert recovered.status_code == 200

    # 6. Logout failure on Redis still revokes refresh token in Postgres and returns 503
    setex_fail_proxy = _FailingRedisProxy(
        real_redis, setex_exc=ResponseError("ERR max requests limit exceeded")
    )
    monkeypatch.setattr(redis_mod, "get_redis_client", lambda: setex_fail_proxy)
    logout_fail = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {access_token}"},
        json={"refresh_token": refresh_token},
    )
    assert logout_fail.status_code == 503
    assert logout_fail.json()["error"]["code"] == "AUTH_REVOCATION_UNAVAILABLE"

    monkeypatch.setattr(redis_mod, "get_redis_client", lambda: real_redis)
    # Refresh token MUST already be revoked in Postgres despite Redis outage
    replay_refresh = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": refresh_token}
    )
    assert replay_refresh.status_code == 401

    # Normal logout revokes access JTI cleanly -> 401 afterwards
    logout_ok = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert logout_ok.status_code == 204
    revoked_me = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"}
    )
    assert revoked_me.status_code == 401
