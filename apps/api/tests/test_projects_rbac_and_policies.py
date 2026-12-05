from fastapi.testclient import TestClient


def _register_user(client: TestClient, email: str, org_name: str) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": email.split("@")[0].title(),
            "password": "StrongPassword!123",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    return resp.json()


def test_multi_tenant_isolation_and_rbac_enforcement(test_client: TestClient) -> None:
    org_a_owner = _register_user(test_client, "owner_a@acme.dev", "Org Alpha")
    org_b_owner = _register_user(test_client, "owner_b@beta.dev", "Org Beta")
    _register_user(test_client, "dev@acme.dev", "Personal Dev Org")

    token_a = org_a_owner["access_token"]
    org_a_id = org_a_owner["active_organization_id"]
    token_b = org_b_owner["access_token"]

    # Owner A creates two projects in Org Alpha
    p1 = test_client.post(
        "/api/v1/projects",
        json={"name": "Checkout UI", "description": "Checkout storefront"},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert p1.status_code == 201
    p1_id = p1.json()["id"]

    p2 = test_client.post(
        "/api/v1/projects",
        json={"name": "Admin Console", "description": "Internal admin"},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert p2.status_code == 201
    p2_id = p2.json()["id"]

    # Org Beta owner cannot see or access Org Alpha's project
    cross_get = test_client.get(
        f"/api/v1/projects/{p1_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert cross_get.status_code == 404

    # Org Beta owner cannot spoof X-Organization-Id for Org Alpha
    spoof_org = test_client.get(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {token_b}", "X-Organization-Id": org_a_id},
    )
    assert spoof_org.status_code == 403

    # Add dev_user as "developer" in Org Alpha and grant access ONLY to p1 via a Team
    add_member = test_client.post(
        "/api/v1/organizations/current/members",
        json={"email": "dev@acme.dev", "role": "developer"},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert add_member.status_code == 201
    dev_id = add_member.json()["user_id"]

    team = test_client.post(
        "/api/v1/teams",
        json={"name": "Checkout Squad"},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert team.status_code == 201
    team_id = team.json()["id"]

    add_tm = test_client.post(
        f"/api/v1/teams/{team_id}/members",
        json={"user_id": dev_id, "role": "developer"},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert add_tm.status_code == 201

    assign_team = test_client.post(
        f"/api/v1/projects/{p1_id}/members",
        json={"team_id": team_id, "role": "developer"},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert assign_team.status_code == 201

    # Dev logs into Org Alpha
    dev_login = test_client.post(
        "/api/v1/auth/login",
        json={"email": "dev@acme.dev", "password": "StrongPassword!123", "organization_id": org_a_id},
    )
    assert dev_login.status_code == 200
    dev_token = dev_login.json()["access_token"]

    # Dev sees p1, NOT p2
    dev_projects = test_client.get("/api/v1/projects", headers={"Authorization": f"Bearer {dev_token}"})
    assert dev_projects.status_code == 200
    visible_ids = [item["id"] for item in dev_projects.json()["items"]]
    assert p1_id in visible_ids
    assert p2_id not in visible_ids

    # Dev cannot update project policy (requires project_admin)
    policy_attempt = test_client.put(
        f"/api/v1/projects/{p1_id}/policy",
        json={
            "allowed_paths": ["frontend/src/components/**"],
            "restricted_paths": ["backend/**"],
            "permissions": {
                "create_components": True,
                "modify_components": True,
                "delete_components": False,
                "modify_backend": False,
                "modify_infrastructure": False,
            },
            "delivery": {
                "automatic_pr_creation": True,
                "automatic_merge": False,
                "human_approval_required": True,
                "max_transformation_cycles": 3,
            },
            "confirm_policy": True,
        },
        headers={"Authorization": f"Bearer {dev_token}"},
    )
    assert policy_attempt.status_code == 403

    # Owner cannot weaken frontend-only security invariant in ProjectPolicy
    unsafe_policy = test_client.put(
        f"/api/v1/projects/{p1_id}/policy",
        json={
            "allowed_paths": ["frontend/src/components/**"],
            "restricted_paths": ["backend/**"],
            "permissions": {
                "create_components": True,
                "modify_components": True,
                "delete_components": False,
                "modify_backend": True,
                "modify_infrastructure": False,
            },
            "delivery": {
                "automatic_pr_creation": True,
                "automatic_merge": False,
                "human_approval_required": True,
                "max_transformation_cycles": 3,
            },
            "confirm_policy": True,
        },
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert unsafe_policy.status_code == 422

    # Valid policy confirmation succeeds and updates dashboard + audit logs
    valid_policy = test_client.put(
        f"/api/v1/projects/{p1_id}/policy",
        json={
            "allowed_paths": ["frontend/src/components/**", "frontend/src/pages/**"],
            "restricted_paths": ["backend/**", "database/**", ".github/workflows/**"],
            "permissions": {
                "create_components": True,
                "modify_components": True,
                "delete_components": False,
                "modify_backend": False,
                "modify_infrastructure": False,
            },
            "delivery": {
                "automatic_pr_creation": True,
                "automatic_merge": False,
                "human_approval_required": True,
                "max_transformation_cycles": 3,
            },
            "confirm_policy": True,
        },
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert valid_policy.status_code == 200
    assert valid_policy.json()["confirmed_at"] is not None

    dashboard = test_client.get("/api/v1/analytics/dashboard", headers={"Authorization": f"Bearer {token_a}"})
    assert dashboard.status_code == 200
    summary = dashboard.json()
    assert summary["projects_count"] == 2
    assert summary["policies_confirmed_count"] == 1
    assert summary["teams_count"] == 1
    assert summary["members_count"] == 2

    audits = test_client.get("/api/v1/audit-logs", headers={"Authorization": f"Bearer {token_a}"})
    assert audits.status_code == 200
    actions = [entry["action"] for entry in audits.json()["items"]]
    assert "project.policy.update" in actions
    assert "project.create" in actions
