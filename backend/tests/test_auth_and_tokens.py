import uuid

import pytest
from httpx import AsyncClient

from app.core.security import hash_password, verify_password


def _unique_email(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"


def test_argon2id_hashing_and_verification() -> None:
    pw = "CorrectHorseBatteryStaple!2026"
    hashed = hash_password(pw)
    assert hashed.startswith("$argon2id$")
    assert verify_password(pw, hashed) is True
    assert verify_password("WrongPassword!", hashed) is False


@pytest.mark.asyncio
async def test_unauthenticated_access_rejected(client: AsyncClient) -> None:
    for method, path in [
        ("GET", "/api/v1/auth/me"),
        ("GET", "/api/v1/organizations"),
        ("GET", "/api/v1/organizations/current"),
        ("GET", "/api/v1/connections"),
        ("GET", "/api/v1/audit-logs"),
    ]:
        resp = await client.request(method, path)
        assert resp.status_code == 401, f"Expected 401 on {method} {path}, got {resp.status_code}"


@pytest.mark.asyncio
async def test_register_login_refresh_reuse_and_logout(client: AsyncClient) -> None:
    email = _unique_email("founder")
    password = "StrongPassword#2026"

    # 1. Register
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": "Alex Founder",
            "organization_name": "Acme Cloud Startup",
            "scale_tier": "startup",
        },
    )
    assert reg.status_code == 201
    reg_data = reg.json()
    assert reg_data["user"]["email"] == email
    assert len(reg_data["memberships"]) == 1
    assert reg_data["memberships"][0]["role_name"] == "owner"

    # Duplicate email conflict
    dup = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": "Alex Duplicate",
            "organization_name": "Other Org",
        },
    )
    assert dup.status_code == 409

    # 2. Login (wrong password vs valid)
    bad_login = await client.post("/api/v1/auth/login", json={"email": email, "password": "wrong"})
    assert bad_login.status_code == 401

    login = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    login_data = login.json()
    access_token = login_data["access_token"]
    refresh_1 = login_data["refresh_token"]

    # 3. /auth/me validates JWT and resolves active role & permissions
    me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me.status_code == 200
    me_data = me.json()
    assert me_data["active_role"] == "owner"
    assert "org:manage" in me_data["permissions"]

    # 4. Refresh rotation works once, and replaying refresh_1 triggers family revocation
    rot = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert rot.status_code == 200
    refresh_2 = rot.json()["refresh_token"]
    assert refresh_2 != refresh_1

    replay = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert replay.status_code == 401

    revoked_next = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_2})
    assert revoked_next.status_code == 401

    # 5. Logout invalidates active JWT immediately via Redis JTI blacklist
    logout = await client.post(
        "/api/v1/auth/logout",
        headers={
            "Authorization": f"Bearer {access_token}",
            "X-Organization-Id": str(login_data["active_organization_id"]),
        },
    )
    assert logout.status_code == 204

    after_logout = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert after_logout.status_code == 401
