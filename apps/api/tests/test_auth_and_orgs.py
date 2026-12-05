from fastapi.testclient import TestClient


def auth_headers(token: str, org_id: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if org_id:
        headers["X-Organization-Id"] = org_id
    return headers


def test_health_and_readiness(test_client: TestClient) -> None:
    health = test_client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    ready = test_client.get("/ready")
    assert ready.status_code == 200
    assert "database" in ready.json()


def test_register_login_refresh_switch_and_logout(test_client: TestClient) -> None:
    reg = test_client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@acme.dev",
            "full_name": "Alice Architect",
            "password": "StrongPassword!123",
            "organization_name": "Acme Frontend",
        },
    )
    assert reg.status_code == 201
    data = reg.json()
    assert data["user"]["email"] == "alice@acme.dev"
    assert len(data["organizations"]) == 1
    org_a_id = data["active_organization_id"]
    access_token = data["access_token"]
    refresh_token = data["refresh_token"]

    me = test_client.get("/api/v1/auth/me", headers=auth_headers(access_token))
    assert me.status_code == 200
    assert me.json()["active_role"] == "organization_owner"

    # Create a second organization and switch into it
    org_b = test_client.post(
        "/api/v1/organizations",
        json={"name": "Acme Platform Labs"},
        headers=auth_headers(access_token),
    )
    assert org_b.status_code == 201
    org_b_id = org_b.json()["id"]
    assert org_b_id != org_a_id

    switched = test_client.post(
        "/api/v1/auth/switch-organization",
        json={"organization_id": org_b_id},
        headers=auth_headers(access_token),
    )
    assert switched.status_code == 200
    assert switched.json()["active_organization_id"] == org_b_id

    # Refresh token rotation
    refreshed = test_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"]

    # Reusing old refresh token must fail
    reused = test_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert reused.status_code == 401

    # Logout revokes current access token
    logout = test_client.post("/api/v1/auth/logout", headers=auth_headers(access_token))
    assert logout.status_code == 204
    after_logout = test_client.get("/api/v1/auth/me", headers=auth_headers(access_token))
    assert after_logout.status_code == 401
