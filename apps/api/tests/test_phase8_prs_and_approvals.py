import io
import json
import subprocess
import tempfile
from collections.abc import Generator
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import create_db_engine, get_db
from app.core.models import Base
from app.core.storage import ArtifactStorageService
from app.main import create_app
from app.modules.integrations.github_client import GitHubAppService
from app.modules.integrations.router import get_github_service
from app.modules.repositories.router import get_workspace_service
from app.modules.repositories.workspace_service import WorkspaceService
from app.modules.sandbox.runner import SandboxRunner
from app.modules.transformation.router import get_artifact_storage, get_sandbox_runner


def _png_bytes(color: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (60, 60), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def phase8_ctx() -> Generator[tuple[TestClient, Path, dict[str, Any]], None, None]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    gh_state: dict[str, Any] = {
        "created_prs": [],
        "remote_state": "open",
        "remote_merged": False,
        "remote_mergeable_state": "clean",
        "remote_head_sha": None,
        "comments": [
            {
                "id": 9001,
                "user": {"login": "staff-reviewer"},
                "body": "Looks responsive on desktop and mobile.",
                "path": "src/components/Sidebar.tsx",
                "commit_id": None,
                "created_at": "2026-12-06T09:00:00Z",
            }
        ],
    }

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        upstream = tmp / "upstream"
        upstream.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-b", "main"], cwd=upstream, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=upstream, check=True)
        subprocess.run(["git", "config", "user.email", "t@acme.dev"], cwd=upstream, check=True)
        (upstream / "package.json").write_text(
            '{"name":"demo","dependencies":{"react":"^18.3.1"},"devDependencies":{"typescript":"^5.6.3","vite":"^5.4.0"}}',
            encoding="utf-8",
        )
        (upstream / "src" / "components").mkdir(parents=True, exist_ok=True)
        (upstream / "src" / "components" / "Sidebar.tsx").write_text(
            "export function Sidebar({ title }: { title: string }) {\n  return <aside>{title}</aside>;\n}\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "add", "."], cwd=upstream, check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=upstream, check=True, capture_output=True)

        def gh_handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/app/installations/321":
                return httpx.Response(200, json={"id": 321, "account": {"login": "acme", "type": "Organization"}})
            if path == "/app/installations/321/access_tokens":
                return httpx.Response(201, json={"token": "ghs_ok", "expires_at": "2099-01-01T00:00:00Z"})
            if path == "/repos/acme/demo":
                return httpx.Response(
                    200,
                    json={
                        "id": 5005,
                        "name": "demo",
                        "full_name": "acme/demo",
                        "owner": {"login": "acme"},
                        "default_branch": "main",
                        "clone_url": upstream.as_uri(),
                        "private": True,
                    },
                )
            if path == "/repos/acme/demo/pulls" and request.method == "POST":
                body = json.loads(request.content.decode("utf-8"))
                head_branch = body["head"]
                ref_proc = subprocess.run(
                    ["git", "rev-parse", f"refs/heads/{head_branch}"],
                    cwd=upstream,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                assert ref_proc.returncode == 0, f"Expected pushed branch {head_branch} in upstream"
                pushed_sha = ref_proc.stdout.strip()
                gh_state["remote_head_sha"] = pushed_sha
                gh_state["created_prs"].append(body)
                return httpx.Response(
                    201,
                    json={
                        "number": 42,
                        "html_url": "https://github.com/acme/demo/pull/42",
                        "state": "open",
                        "merged": False,
                        "mergeable_state": "clean",
                        "head": {"sha": pushed_sha, "ref": head_branch},
                        "base": {"ref": body["base"]},
                    },
                )
            if path == "/repos/acme/demo/pulls/42" and request.method == "GET":
                return httpx.Response(
                    200,
                    json={
                        "number": 42,
                        "html_url": "https://github.com/acme/demo/pull/42",
                        "state": gh_state["remote_state"],
                        "merged": gh_state["remote_merged"],
                        "mergeable_state": gh_state["remote_mergeable_state"],
                        "head": {"sha": gh_state["remote_head_sha"]},
                    },
                )
            if path == "/repos/acme/demo/pulls/42/comments" and request.method == "GET":
                return httpx.Response(200, json=gh_state["comments"])
            return httpx.Response(404, json={"message": "not found"})

        gh = GitHubAppService(app_id="321", private_key_pem=priv_pem, transport=httpx.MockTransport(gh_handler))
        ws = WorkspaceService(workspace_root=tmp / "workspaces")
        runner = SandboxRunner(workspace_root=tmp / "workspaces")
        storage = ArtifactStorageService(artifact_root=tmp / "artifacts")

        engine = create_db_engine(f"sqlite:///{tmp / 'phase8.db'}")
        Base.metadata.create_all(bind=engine)
        TestingSession = sessionmaker(bind=engine, autocommit=False, autoflush=False, class_=Session)

        app = create_app()

        def override_get_db() -> Generator[Session, None, None]:
            db = TestingSession()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_github_service] = lambda: gh
        app.dependency_overrides[get_workspace_service] = lambda: ws
        app.dependency_overrides[get_sandbox_runner] = lambda: runner
        app.dependency_overrides[get_artifact_storage] = lambda: storage

        with TestClient(app) as client:
            yield client, upstream, gh_state
        engine.dispose()


def _login_in_org(client: TestClient, email: str, password: str, org_id: str) -> dict[str, str]:
    login_res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    sw = client.post(
        "/api/v1/auth/switch-organization",
        json={"organization_id": org_id},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert sw.status_code == 200
    return {"Authorization": f"Bearer {sw.json()['access_token']}"}


def test_pr_creation_rbac_sha_bound_approval_and_sync(
    phase8_ctx: tuple[TestClient, Path, dict[str, Any]],
) -> None:
    client, upstream, gh_state = phase8_ctx

    # 1. Owner registers org, developer & reviewer join org
    owner_reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@acme.dev",
            "full_name": "Org Owner",
            "password": "StrongPassword!123",
            "organization_name": "Acme Delivery",
        },
    ).json()
    org_id = owner_reg["active_organization_id"]
    owner_headers = {"Authorization": f"Bearer {owner_reg['access_token']}"}

    dev_reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "dev@acme.dev",
            "full_name": "Frontend Dev",
            "password": "StrongPassword!123",
            "organization_name": "Dev Personal",
        },
    ).json()
    rev_reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "rev@acme.dev",
            "full_name": "Staff Reviewer",
            "password": "StrongPassword!123",
            "organization_name": "Reviewer Personal",
        },
    ).json()
    dev_user_id = dev_reg["user"]["id"]
    rev_user_id = rev_reg["user"]["id"]
    assert (
        client.post(
            "/api/v1/organizations/current/members",
            json={"email": "dev@acme.dev", "role": "developer"},
            headers=owner_headers,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/organizations/current/members",
            json={"email": "rev@acme.dev", "role": "reviewer"},
            headers=owner_headers,
        ).status_code
        == 201
    )

    dev_headers = _login_in_org(client, "dev@acme.dev", "StrongPassword!123", org_id)
    rev_headers = _login_in_org(client, "rev@acme.dev", "StrongPassword!123", org_id)

    # 2. Setup project, grant dev & reviewer project membership, GitHub repo, snapshot, components, requirement
    project_id = client.post("/api/v1/projects", json={"name": "Checkout UI"}, headers=owner_headers).json()["id"]
    assert (
        client.post(
            f"/api/v1/projects/{project_id}/members",
            json={"user_id": dev_user_id, "role": "developer"},
            headers=owner_headers,
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/projects/{project_id}/members",
            json={"user_id": rev_user_id, "role": "reviewer"},
            headers=owner_headers,
        ).status_code
        == 201
    )
    conn_id = client.post(
        "/api/v1/integrations/github/connections", json={"installation_id": 321}, headers=owner_headers
    ).json()["id"]
    repo_id = client.post(
        "/api/v1/repositories",
        json={"project_id": project_id, "integration_connection_id": conn_id, "owner": "acme", "name": "demo"},
        headers=owner_headers,
    ).json()["id"]
    snap_id = client.post(
        f"/api/v1/repositories/{repo_id}/snapshots", json={"branch": "main"}, headers=owner_headers
    ).json()["id"]
    client.post(f"/api/v1/components/snapshots/{snap_id}/analyze", headers=owner_headers)

    cr_id = client.post(
        "/api/v1/requirements",
        json={
            "project_id": project_id,
            "snapshot_id": snap_id,
            "title": "Modernize Sidebar responsiveness",
            "description": "Upgrade Sidebar component to collapsible glass drawer while keeping existing behavior.",
            "target_component_names": ["Sidebar"],
        },
        headers=dev_headers,
    ).json()["id"]

    exec_1 = client.post(f"/api/v1/transformations/{cr_id}/execute", json={}, headers=dev_headers)
    assert exec_1.status_code == 200
    sha_1 = exec_1.json()["commit_sha"]
    assert sha_1

    assert client.post(f"/api/v1/tests/{cr_id}/run", headers=dev_headers).status_code == 200
    assert (
        client.post(f"/api/v1/comparisons/{cr_id}/run", json={"threshold": 0.05}, headers=dev_headers).status_code
        == 200
    )

    # 3. Create PR (pushes real branch to upstream + builds markdown report via ReviewAndReportingAgent)
    pr_res = client.post(f"/api/v1/pull-requests/{cr_id}/create", json={}, headers=dev_headers)
    assert pr_res.status_code == 201
    pr_data = pr_res.json()
    pr_id = pr_data["id"]
    assert pr_data["pr_number"] == 42
    assert pr_data["head_commit_sha"] == sha_1
    assert pr_data["status"] == "open"
    assert "### 1. Transformation Objective" in pr_data["description"]
    assert sha_1 in pr_data["description"]
    assert "src/components/Sidebar.tsx" in pr_data["description"]
    assert "### 4. Automated Test Validation" in pr_data["description"]
    assert "### 5. Multi-Viewport Visual Comparison" in pr_data["description"]

    # Upstream git repo received the pushed branch with commit sha_1
    upstream_sha = subprocess.run(
        ["git", "rev-parse", f"refs/heads/{pr_data['branch_name']}"],
        cwd=upstream,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert upstream_sha == sha_1

    dash_before = client.get("/api/v1/analytics/dashboard", headers=owner_headers).json()
    assert dash_before["pending_approvals_count"] == 1

    # 4. RBAC check: developer cannot approve/review PR (403); reviewer can (201)
    dev_review = client.post(
        f"/api/v1/pull-requests/{pr_id}/review",
        json={"decision": "approved", "comment": "Self approving"},
        headers=dev_headers,
    )
    assert dev_review.status_code == 403

    rev_approve_1 = client.post(
        f"/api/v1/pull-requests/{pr_id}/review",
        json={"decision": "approved", "comment": "Cycle 1 verified."},
        headers=rev_headers,
    )
    assert rev_approve_1.status_code == 201
    appr_1 = rev_approve_1.json()
    assert appr_1["reviewed_commit_sha"] == sha_1
    assert appr_1["is_valid"] is True

    dash_approved = client.get("/api/v1/analytics/dashboard", headers=owner_headers).json()
    assert dash_approved["pending_approvals_count"] == 0

    # 5. Reviewer later requests changes -> Developer executes Cycle 2 -> new commit SHA invalidates sha_1 approval!
    assert (
        client.post(
            f"/api/v1/pull-requests/{pr_id}/review",
            json={"decision": "changes_requested", "comment": "Refine Cycle 2 spacing"},
            headers=rev_headers,
        ).status_code
        == 201
    )
    exec_2 = client.post(
        f"/api/v1/transformations/{cr_id}/execute",
        json={"cycle_feedback": "Refine responsive spacing for Cycle 2"},
        headers=dev_headers,
    )
    assert exec_2.status_code == 200
    sha_2 = exec_2.json()["commit_sha"]
    assert sha_2 and sha_2 != sha_1

    pr_after_c2 = client.get(f"/api/v1/pull-requests/{pr_id}", headers=rev_headers).json()
    assert pr_after_c2["head_commit_sha"] == sha_2
    old_approved = next(a for a in pr_after_c2["approvals"] if a["id"] == appr_1["id"])
    assert old_approved["is_valid"] is False

    # Dashboard reflects PR now awaits fresh approval for sha_2
    assert client.get("/api/v1/analytics/dashboard", headers=owner_headers).json()["pending_approvals_count"] == 1

    # 6. Reviewer approves sha_2, then remote branch gets sha_3 -> /sync invalidates sha_2 approval!
    rev_approve_2 = client.post(
        f"/api/v1/pull-requests/{pr_id}/review",
        json={"decision": "approved", "comment": "Cycle 2 looks clean."},
        headers=rev_headers,
    )
    assert rev_approve_2.status_code == 201
    assert rev_approve_2.json()["reviewed_commit_sha"] == sha_2

    sha_3 = "f" * 40
    gh_state["remote_head_sha"] = sha_3
    sync_stale = client.post(f"/api/v1/pull-requests/{pr_id}/sync", headers=rev_headers)
    assert sync_stale.status_code == 200
    assert sync_stale.json()["invalidated_approvals_count"] == 1
    assert sync_stale.json()["pull_request"]["head_commit_sha"] == sha_3

    # Reviewer approves latest remote commit sha_3, then PR merges remotely and syncs
    rev_approve_3 = client.post(
        f"/api/v1/pull-requests/{pr_id}/review",
        json={"decision": "approved", "comment": "Re-approved on latest SHA."},
        headers=rev_headers,
    )
    assert rev_approve_3.status_code == 201
    assert rev_approve_3.json()["reviewed_commit_sha"] == sha_3

    gh_state["remote_merged"] = True
    gh_state["remote_state"] = "closed"
    sync_res = client.post(f"/api/v1/pull-requests/{pr_id}/sync", headers=rev_headers)
    assert sync_res.status_code == 200
    sdata = sync_res.json()
    assert sdata["pull_request"]["status"] == "merged"
    assert sdata["pull_request"]["mergeable_state"] == "clean"
    assert len(sdata["review_comments"]) == 1
    assert sdata["review_comments"][0]["author"] == "staff-reviewer"
