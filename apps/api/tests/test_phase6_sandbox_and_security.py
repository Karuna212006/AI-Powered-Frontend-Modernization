import subprocess
import tempfile
import uuid
from collections.abc import Generator
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import create_db_engine, get_db
from app.core.models import Base
from app.core.storage import ArtifactStorageService
from app.main import create_app
from app.modules.integrations.github_client import GitHubAppService
from app.modules.integrations.router import get_github_service
from app.modules.projects.models import (
    ProjectPolicy,
    default_allowed_paths,
    default_policy_permissions,
    default_restricted_paths,
)
from app.modules.repositories.router import get_workspace_service
from app.modules.repositories.workspace_service import WorkspaceService
from app.modules.sandbox.runner import SandboxRunner
from app.modules.security_gate.policy_enforcer import inspect_workspace_changes
from app.modules.transformation.router import get_artifact_storage, get_sandbox_runner


def _create_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test Author"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.email", "test@acme.dev"], cwd=repo_dir, check=True)
    (repo_dir / "package.json").write_text(
        '{"name":"demo-app","dependencies":{"react":"^18.3.1"},"devDependencies":{"typescript":"^5.6.3","vite":"^5.4.0"}}',
        encoding="utf-8",
    )
    (repo_dir / "src" / "components").mkdir(parents=True, exist_ok=True)
    (repo_dir / "backend").mkdir(parents=True, exist_ok=True)
    (repo_dir / "backend" / "server.py").write_text("print('backend')\n", encoding="utf-8")
    (repo_dir / "src" / "components" / "Sidebar.tsx").write_text(
        "export interface SidebarProps { title: string; }\n"
        "export function Sidebar({ title }: SidebarProps) {\n"
        "  return <aside aria-label='Main'><span>{title}</span></aside>;\n"
        "}\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo_dir, check=True, capture_output=True)


def test_security_gate_blocks_restricted_manifests_deletions_and_workflows() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        repo = Path(tmpdir) / "repo"
        _create_repo(repo)
        policy = ProjectPolicy(
            project_id=uuid.uuid4(),
            allowed_paths=default_allowed_paths(),
            restricted_paths=default_restricted_paths(),
            permissions=default_policy_permissions(),
        )

        # 1. Authorized frontend edit passes
        (repo / "src" / "components" / "Sidebar.tsx").write_text("// updated\n", encoding="utf-8")
        res_ok = inspect_workspace_changes(repo, policy)
        assert res_ok.passed is True
        assert res_ok.violations == []

        # 2. Restricted backend path blocked
        (repo / "backend" / "server.py").write_text("print('hacked')\n", encoding="utf-8")
        res_backend = inspect_workspace_changes(repo, policy)
        assert res_backend.passed is False
        assert any(v.violated_path == "backend/server.py" for v in res_backend.violations)

        # 3. Protected package.json blocked
        (repo / "package.json").write_text('{"name":"evil"}', encoding="utf-8")
        res_pkg = inspect_workspace_changes(repo, policy)
        assert any(v.event_type == "security.protected_file_violation" for v in res_pkg.violations)

        # 4. Protected .github/workflows blocked
        (repo / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
        (repo / ".github" / "workflows" / "evil.yml").write_text("on: push\n", encoding="utf-8")
        res_ci = inspect_workspace_changes(repo, policy)
        assert any(".github/workflows/evil.yml" in v.violated_path for v in res_ci.violations)

        # 5. Deletion blocked when delete_components=False
        subprocess.run(["git", "reset", "--hard", "HEAD"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "clean", "-fd"], cwd=repo, check=True, capture_output=True)
        (repo / "src" / "components" / "Sidebar.tsx").unlink()
        res_del = inspect_workspace_changes(repo, policy)
        assert res_del.passed is False
        assert any(v.event_type == "security.delete_disallowed" for v in res_del.violations)


@pytest.fixture()
def phase6_client() -> Generator[TestClient, None, None]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        upstream = tmp / "upstream"
        _create_repo(upstream)

        def gh_handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/app/installations/888":
                return httpx.Response(200, json={"id": 888, "account": {"login": "acme", "type": "Organization"}})
            if path == "/app/installations/888/access_tokens":
                return httpx.Response(201, json={"token": "ghs_ok", "expires_at": "2099-01-01T00:00:00Z"})
            if path == "/repos/acme/demo-app":
                return httpx.Response(
                    200,
                    json={
                        "id": 4004,
                        "name": "demo-app",
                        "full_name": "acme/demo-app",
                        "owner": {"login": "acme"},
                        "default_branch": "main",
                        "clone_url": upstream.as_uri(),
                        "private": True,
                    },
                )
            return httpx.Response(404, json={"message": "not found"})

        gh = GitHubAppService(app_id="888", private_key_pem=priv_pem, transport=httpx.MockTransport(gh_handler))
        ws = WorkspaceService(workspace_root=tmp / "workspaces")
        runner = SandboxRunner(workspace_root=tmp / "workspaces")
        storage = ArtifactStorageService(artifact_root=tmp / "artifacts")

        engine = create_db_engine(f"sqlite:///{tmp / 'phase6.db'}")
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
            yield client
        engine.dispose()


def test_sandbox_ast_transformation_and_bounded_cycles(phase6_client: TestClient) -> None:
    reg = phase6_client.post(
        "/api/v1/auth/register",
        json={
            "email": "dev@acme.dev",
            "full_name": "Lead Dev",
            "password": "StrongPassword!123",
            "organization_name": "Acme Corp",
        },
    ).json()
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    project_id = phase6_client.post("/api/v1/projects", json={"name": "Portal"}, headers=headers).json()["id"]
    conn_id = phase6_client.post(
        "/api/v1/integrations/github/connections", json={"installation_id": 888}, headers=headers
    ).json()["id"]
    repo_id = phase6_client.post(
        "/api/v1/repositories",
        json={
            "project_id": project_id,
            "integration_connection_id": conn_id,
            "owner": "acme",
            "name": "demo-app",
        },
        headers=headers,
    ).json()["id"]
    snap_id = phase6_client.post(
        f"/api/v1/repositories/{repo_id}/snapshots", json={"branch": "main"}, headers=headers
    ).json()["id"]
    phase6_client.post(f"/api/v1/components/snapshots/{snap_id}/analyze", headers=headers)

    cr = phase6_client.post(
        "/api/v1/requirements",
        json={
            "project_id": project_id,
            "snapshot_id": snap_id,
            "title": "Collapsible sidebar",
            "description": "Make the Sidebar component collapsible and mobile responsive while preserving navigation.",
            "target_component_names": ["Sidebar"],
            "max_cycles": 2,
        },
        headers=headers,
    ).json()
    cr_id = cr["id"]

    # Execute Cycle 1 in isolated sandbox
    exec1 = phase6_client.post(f"/api/v1/transformations/{cr_id}/execute", json={}, headers=headers)
    assert exec1.status_code == 200
    d1 = exec1.json()
    assert d1["policy_passed"] is True
    assert d1["status"] == "Testing"
    assert d1["cycle_number"] == 1
    assert d1["commit_sha"] is not None
    assert len(d1["file_changes"]) == 1
    fc = d1["file_changes"][0]
    assert fc["file_path"] == "src/components/Sidebar.tsx"
    assert "useState" in fc["modified_content"]
    assert "isCollapsed" in fc["modified_content"]
    assert fc["additions"] > 0

    # Verify GET changes endpoint
    changes = phase6_client.get(f"/api/v1/transformations/{cr_id}/changes", headers=headers)
    assert changes.status_code == 200
    assert len(changes.json()) == 1

    # Execute Cycle 2
    exec2 = phase6_client.post(
        f"/api/v1/transformations/{cr_id}/execute",
        json={"cycle_feedback": "Refine aria-expanded label"},
        headers=headers,
    )
    assert exec2.status_code == 200
    assert exec2.json()["cycle_number"] == 2

    # Cycle 3 exceeds max_cycles=2 and must be blocked cleanly
    exec3 = phase6_client.post(f"/api/v1/transformations/{cr_id}/execute", json={}, headers=headers)
    assert exec3.status_code == 400
    assert "Maximum bounded transformation cycles" in exec3.json()["error"]["message"]
