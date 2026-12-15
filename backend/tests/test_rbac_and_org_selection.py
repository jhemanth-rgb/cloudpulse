import uuid

import pytest
from httpx import AsyncClient


def _email(tag: str) -> str:
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


@pytest.mark.asyncio
async def test_org_selection_and_rbac_enforcement(client: AsyncClient) -> None:
    pw = "SecurePass#2026"

    # Register Owner and Viewer users
    owner_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": _email("owner"),
            "password": pw,
            "full_name": "Org Owner",
            "organization_name": "Enterprise Alpha",
            "scale_tier": "enterprise",
        },
    )
    assert owner_reg.status_code == 201
    owner_token = owner_reg.json()["access_token"]
    org_alpha_id = owner_reg.json()["active_organization_id"]

    viewer_email = _email("viewer")
    viewer_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": viewer_email,
            "password": pw,
            "full_name": "Finance Viewer",
            "organization_name": "Viewer Personal Org",
        },
    )
    assert viewer_reg.status_code == 201
    viewer_token = viewer_reg.json()["access_token"]

    # Viewer cannot access Enterprise Alpha before membership
    unauthorized_org = await client.get(
        "/api/v1/organizations/current",
        headers={
            "Authorization": f"Bearer {viewer_token}",
            "X-Organization-Id": org_alpha_id,
        },
    )
    assert unauthorized_org.status_code == 403

    # Owner creates a second org and selects it
    second_org = await client.post(
        "/api/v1/organizations",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"name": "Enterprise Beta", "reporting_currency": "EUR", "scale_tier": "growth"},
    )
    assert second_org.status_code == 201
    org_beta_id = second_org.json()["id"]

    beta_cur = await client.get(
        "/api/v1/organizations/current",
        headers={
            "Authorization": f"Bearer {owner_token}",
            "X-Organization-Id": org_beta_id,
        },
    )
    assert beta_cur.status_code == 200
    assert beta_cur.json()["reporting_currency"] == "EUR"

    # Owner invites viewer user to Enterprise Alpha as 'viewer'
    invite = await client.post(
        "/api/v1/organizations/members",
        headers={
            "Authorization": f"Bearer {owner_token}",
            "X-Organization-Id": org_alpha_id,
        },
        json={"email": viewer_email, "role_name": "viewer"},
    )
    assert invite.status_code == 201
    viewer_user_id = invite.json()["user_id"]

    # Now viewer can read org_alpha_id
    allowed_read = await client.get(
        "/api/v1/organizations/current",
        headers={
            "Authorization": f"Bearer {viewer_token}",
            "X-Organization-Id": org_alpha_id,
        },
    )
    assert allowed_read.status_code == 200
    assert allowed_read.json()["name"] == "Enterprise Alpha"

    # Viewer is blocked (403) on admin/owner/analyst write actions inside Enterprise Alpha
    for method, path, body in [
        ("PATCH", "/api/v1/organizations/current", {"name": "Hacked Org"}),
        ("GET", "/api/v1/organizations/members", None),
        (
            "POST",
            "/api/v1/connections",
            {
                "provider_key": "aws",
                "display_name": "Blocked AWS",
                "auth_mode": "upload_only",
            },
        ),
        ("GET", "/api/v1/audit-logs", None),
    ]:
        resp = await client.request(
            method,
            path,
            headers={
                "Authorization": f"Bearer {viewer_token}",
                "X-Organization-Id": org_alpha_id,
            },
            json=body,
        )
        assert resp.status_code == 403, f"Expected 403 on {method} {path}, got {resp.status_code}"

    # Admin cannot promote self/user to owner, but Owner can create connection & read audit logs
    promote_admin = await client.patch(
        f"/api/v1/organizations/members/{viewer_user_id}",
        headers={
            "Authorization": f"Bearer {owner_token}",
            "X-Organization-Id": org_alpha_id,
        },
        json={"role_name": "admin"},
    )
    assert promote_admin.status_code == 200
    assert promote_admin.json()["role_name"] == "admin"

    admin_promote_owner = await client.patch(
        f"/api/v1/organizations/members/{viewer_user_id}",
        headers={
            "Authorization": f"Bearer {viewer_token}",
            "X-Organization-Id": org_alpha_id,
        },
        json={"role_name": "owner"},
    )
    assert admin_promote_owner.status_code == 403

    conn = await client.post(
        "/api/v1/connections",
        headers={
            "Authorization": f"Bearer {owner_token}",
            "X-Organization-Id": org_alpha_id,
        },
        json={
            "provider_key": "aws",
            "display_name": "AWS ReadOnly CUR",
            "auth_mode": "aws_iam_role",
            "credentials": {"role_arn": "arn:aws:iam::123456789012:role/CloudPulseReadOnly"},
            "config_metadata": {"bucket": "my-cur-bucket", "prefix": "cur/"},
        },
    )
    assert conn.status_code == 201
    conn_data = conn.json()
    assert conn_data["external_id"].startswith("cp-")
    assert "credentials" not in conn_data

    audit_resp = await client.get(
        "/api/v1/audit-logs",
        headers={
            "Authorization": f"Bearer {owner_token}",
            "X-Organization-Id": org_alpha_id,
        },
    )
    assert audit_resp.status_code == 200
    actions = {item["action"] for item in audit_resp.json()["items"]}
    assert "connector.created" in actions
    assert "member.added" in actions
