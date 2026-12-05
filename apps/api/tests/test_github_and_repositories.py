import hashlib
import hmac
import json
import subprocess
import tempfile
from collections.abc import Generator
from pathlib import Path

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import create_db_engine, get_db
from app.core.models import Base
from app.main import create_app
from app.modules.integrations.github_client import GitHubAppService
from app.modules.integrations.router import get_github_service
from app.modules.repositories.router import get_workspace_service
from app.modules.repositories.workspace_service import WorkspaceService


def _generate_test_rsa_pem() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    pub_pem = (
        key.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("utf-8")
    )
    return priv_pem, pub_pem


def _create_local_git_repo(repo_dir: Path) -> str:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test Author"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.email", "test@acme.dev"], cwd=repo_dir, check=True)
    (repo_dir / "package.json").write_text('{"name":"sample-app","version":"1.0.0"}', encoding="utf-8")
    (repo_dir / "src").mkdir(exist_ok=True)
    (repo_dir / "src" / "Sidebar.tsx").write_text(
        "export function Sidebar() { return <aside>Nav</aside>; }\n", encoding="utf-8"
    )
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    subprocess.run(["git", "commit", "-m", "Initial frontend commit"], cwd=repo_dir, check=True, capture_output=True)
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo_dir, check=True, capture_output=True, text=True
    ).stdout.strip()
    return sha


@pytest.fixture()
def phase2_env() -> Generator[tuple[TestClient, Path, str, str], None, None]:
    priv_pem, pub_pem = _generate_test_rsa_pem()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        upstream_repo = tmp / "upstream-react-app"
        initial_sha = _create_local_git_repo(upstream_repo)
        workspace_root = tmp / "workspaces"

        def mock_github_handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/app/installations/98765" and request.method == "GET":
                return httpx.Response(
                    200,
                    json={
                        "id": 98765,
                        "app_slug": "eftp-enterprise-app",
                        "repository_selection": "selected",
                        "account": {"login": "acme-org", "type": "Organization"},
                        "permissions": {"contents": "write", "pull_requests": "write"},
                    },
                )
            if path == "/app/installations/98765/access_tokens" and request.method == "POST":
                return httpx.Response(
                    201,
                    json={"token": "ghs_ephemeral_test_token", "expires_at": "2099-01-01T00:00:00Z"},
                )
            if path == "/installation/repositories":
                return httpx.Response(
                    200,
                    json={
                        "repositories": [
                            {
                                "id": 1001,
                                "name": "storefront-web",
                                "full_name": "acme-org/storefront-web",
                                "owner": {"login": "acme-org"},
                                "default_branch": "main",
                                "clone_url": upstream_repo.as_uri(),
                                "private": True,
                                "description": "React + TS + Vite Storefront",
                            }
                        ]
                    },
                )
            if path == "/repos/acme-org/storefront-web":
                return httpx.Response(
                    200,
                    json={
                        "id": 1001,
                        "name": "storefront-web",
                        "full_name": "acme-org/storefront-web",
                        "owner": {"login": "acme-org"},
                        "default_branch": "main",
                        "clone_url": upstream_repo.as_uri(),
                        "private": True,
                    },
                )
            if path == "/repos/acme-org/storefront-web/branches":
                return httpx.Response(
                    200,
                    json=[{"name": "main", "commit": {"sha": initial_sha}, "protected": True}],
                )
            if path == "/repos/acme-org/storefront-web/commits":
                return httpx.Response(
                    200,
                    json=[
                        {
                            "sha": initial_sha,
                            "commit": {
                                "message": "Initial frontend commit",
                                "author": {"name": "Test Author", "date": "2026-12-05T10:00:00Z"},
                            },
                        }
                    ],
                )
            return httpx.Response(404, json={"message": f"Unhandled mock path: {path}"})

        gh_service = GitHubAppService(
            app_id="123456",
            private_key_pem=priv_pem,
            transport=httpx.MockTransport(mock_github_handler),
        )
        ws_service = WorkspaceService(workspace_root=workspace_root)

        db_path = tmp / "phase2_test.db"
        engine = create_db_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(bind=engine)
        TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, class_=Session)

        app = create_app()

        def override_get_db() -> Generator[Session, None, None]:
            db = TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_github_service] = lambda: gh_service
        app.dependency_overrides[get_workspace_service] = lambda: ws_service

        # Verify RS256 JWT generation directly against public key
        app_jwt = gh_service.generate_app_jwt()
        claims = jwt.decode(app_jwt, pub_pem, algorithms=["RS256"])
        assert claims["iss"] == "123456"

        with TestClient(app) as client:
            yield client, workspace_root, initial_sha, priv_pem
        engine.dispose()


def test_github_connection_repo_snapshot_and_isolation(phase2_env) -> None:
    client, _ws_root, initial_sha, _ = phase2_env

    # Register Org A owner and Org B owner
    reg_a = client.post(
        "/api/v1/auth/register",
        json={
            "email": "admin@acme.dev",
            "full_name": "Acme Admin",
            "password": "StrongPassword!123",
            "organization_name": "Acme Org",
        },
    ).json()
    token_a = reg_a["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    reg_b = client.post(
        "/api/v1/auth/register",
        json={
            "email": "other@beta.dev",
            "full_name": "Beta Admin",
            "password": "StrongPassword!123",
            "organization_name": "Beta Org",
        },
    ).json()
    headers_b = {"Authorization": f"Bearer {reg_b['access_token']}"}

    # Create project in Org A
    proj = client.post("/api/v1/projects", json={"name": "Storefront"}, headers=headers_a)
    assert proj.status_code == 201
    project_id = proj.json()["id"]

    # Connect GitHub App installation
    conn = client.post("/api/v1/integrations/github/connections", json={"installation_id": 98765}, headers=headers_a)
    assert conn.status_code == 201
    conn_id = conn.json()["id"]
    assert conn.json()["account_login"] == "acme-org"

    # List remote repositories via installation
    remote_repos = client.get(f"/api/v1/integrations/github/connections/{conn_id}/repositories", headers=headers_a)
    assert remote_repos.status_code == 200
    assert remote_repos.json()[0]["full_name"] == "acme-org/storefront-web"

    # Link repository to project
    linked = client.post(
        "/api/v1/repositories",
        json={
            "project_id": project_id,
            "integration_connection_id": conn_id,
            "owner": "acme-org",
            "name": "storefront-web",
        },
        headers=headers_a,
    )
    assert linked.status_code == 201
    repo_id = linked.json()["id"]

    # Cross-tenant Org B cannot view Org A repository
    assert client.get(f"/api/v1/repositories/{repo_id}", headers=headers_b).status_code == 404

    # Fetch branches & commits
    branches = client.get(f"/api/v1/repositories/{repo_id}/branches", headers=headers_a)
    assert branches.status_code == 200
    assert branches.json()[0]["commit_sha"] == initial_sha

    commits = client.get(f"/api/v1/repositories/{repo_id}/commits", headers=headers_a)
    assert commits.status_code == 200
    assert commits.json()[0]["sha"] == initial_sha

    # Clone isolated snapshot using real git CLI
    snap = client.post(f"/api/v1/repositories/{repo_id}/snapshots", json={"branch": "main"}, headers=headers_a)
    assert snap.status_code == 201
    snap_data = snap.json()
    assert snap_data["commit_sha"] == initial_sha
    assert snap_data["file_count"] == 2
    snap_id = snap_data["id"]

    # List extracted files and read Sidebar.tsx
    files = client.get(f"/api/v1/repositories/snapshots/{snap_id}/files", headers=headers_a)
    assert files.status_code == 200
    paths = [f["file_path"] for f in files.json()["items"]]
    assert "src/Sidebar.tsx" in paths
    assert "package.json" in paths

    content = client.get(
        f"/api/v1/repositories/snapshots/{snap_id}/file-content",
        params={"path": "src/Sidebar.tsx"},
        headers=headers_a,
    )
    assert content.status_code == 200
    assert "export function Sidebar()" in content.json()["content"]

    # Path traversal attempt must be rejected
    traversal = client.get(
        f"/api/v1/repositories/snapshots/{snap_id}/file-content",
        params={"path": "../../phase2_test.db"},
        headers=headers_a,
    )
    assert traversal.status_code == 400


def test_github_webhook_signature_and_workspace_branch_diff(phase2_env, monkeypatch) -> None:
    client, workspace_root, initial_sha, _ = phase2_env
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "super-secret-webhook")
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": "hook@acme.dev",
                "full_name": "Hook Admin",
                "password": "StrongPassword!123",
                "organization_name": "Hook Org",
            },
        ).json()
        headers = {"Authorization": f"Bearer {reg['access_token']}"}
        conn = client.post("/api/v1/integrations/github/connections", json={"installation_id": 98765}, headers=headers)
        assert conn.status_code == 201

        payload_bytes = json.dumps({"action": "suspend", "installation": {"id": 98765}}).encode("utf-8")
        bad = client.post(
            "/api/v1/webhooks/github",
            content=payload_bytes,
            headers={"X-GitHub-Event": "installation", "X-Hub-Signature-256": "sha256=invalid"},
        )
        assert bad.status_code == 401

        sig = "sha256=" + hmac.new(b"super-secret-webhook", payload_bytes, hashlib.sha256).hexdigest()
        good = client.post(
            "/api/v1/webhooks/github",
            content=payload_bytes,
            headers={"X-GitHub-Event": "installation", "X-Hub-Signature-256": sig},
        )
        assert good.status_code == 202

        conns = client.get("/api/v1/integrations/github/connections", headers=headers).json()
        assert conns[0]["status"] == "suspended"
    finally:
        get_settings.cache_clear()

    # Verify WorkspaceService branch + commit + diff lifecycle directly
    ws = WorkspaceService(workspace_root=workspace_root)
    source_repo = workspace_root.parent / "upstream-react-app"
    import uuid

    cloned = ws.clone_snapshot(
        organization_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        snapshot_id=uuid.uuid4(),
        clone_url=source_repo.as_uri(),
        branch="main",
    )
    assert cloned.commit_sha == initial_sha
    ws.create_branch(cloned.workspace_path, "eftp/sidebar-update")
    (cloned.workspace_path / "src" / "Sidebar.tsx").write_text(
        "export function Sidebar() { return <aside data-collapsible='true'>Nav</aside>; }\n", encoding="utf-8"
    )
    new_sha = ws.commit_changes(cloned.workspace_path, message="feat: make sidebar collapsible")
    assert new_sha != initial_sha
    diff = ws.get_diff(cloned.workspace_path, base_ref=initial_sha, head_ref=new_sha)
    assert "data-collapsible='true'" in diff
