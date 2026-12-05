import subprocess
import tempfile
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
from app.main import create_app
from app.modules.integrations.github_client import GitHubAppService
from app.modules.integrations.router import get_github_service
from app.modules.repositories.router import get_workspace_service
from app.modules.repositories.workspace_service import WorkspaceService


def _create_react_vite_repo(repo_dir: Path) -> str:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test Author"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.email", "test@acme.dev"], cwd=repo_dir, check=True)

    (repo_dir / "package.json").write_text(
        '{"name":"demo-vite","dependencies":{"react":"^18.3.1"},"devDependencies":{"typescript":"^5.6.3","vite":"^5.4.0","tailwindcss":"^3.4.0","vitest":"^2.1.5"}}',
        encoding="utf-8",
    )
    (repo_dir / "src" / "components" / "ui").mkdir(parents=True, exist_ok=True)
    (repo_dir / "src" / "pages").mkdir(parents=True, exist_ok=True)

    (repo_dir / "src" / "index.css").write_text(
        ":root { --color-primary: #1d4ed8; --space-card: 16px; }\n",
        encoding="utf-8",
    )
    (repo_dir / "src" / "components" / "ui" / "Button.tsx").write_text(
        "export interface ButtonProps { label: string; disabled?: boolean; }\n"
        "export function Button({ label, disabled = false }: ButtonProps) {\n"
        "  return <button disabled={disabled}>{label}</button>;\n"
        "}\n",
        encoding="utf-8",
    )
    (repo_dir / "src" / "components" / "Sidebar.tsx").write_text(
        'import { useState } from "react";\n'
        'import { Button } from "./ui/Button";\n'
        'import "../index.css";\n'
        "export interface SidebarProps { title: string; }\n"
        "export const Sidebar = ({ title }: SidebarProps) => {\n"
        "  const [collapsed, setCollapsed] = useState(false);\n"
        "  return <aside data-collapsed={collapsed}><span>{title}</span><Button label='Toggle' /></aside>;\n"
        "};\n",
        encoding="utf-8",
    )
    (repo_dir / "src" / "pages" / "DashboardPage.tsx").write_text(
        'import { Sidebar } from "../components/Sidebar";\n'
        'import { Button } from "../components/ui/Button";\n'
        "export default function DashboardPage() {\n"
        "  return <main><Sidebar title='Overview' /><Button label='Refresh' /></main>;\n"
        "}\n",
        encoding="utf-8",
    )
    (repo_dir / "src" / "components" / "Sidebar.test.tsx").write_text(
        'import { Sidebar } from "./Sidebar";\nconsole.log(Sidebar);\n',
        encoding="utf-8",
    )

    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    subprocess.run(
        ["git", "commit", "-m", "feat: initial react vite app"], cwd=repo_dir, check=True, capture_output=True
    )
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo_dir, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture()
def phase3_client() -> Generator[tuple[TestClient, str], None, None]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        upstream = tmp / "react-vite-upstream"
        commit_sha = _create_react_vite_repo(upstream)
        ws_root = tmp / "workspaces"

        def mock_handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/app/installations/555":
                return httpx.Response(
                    200,
                    json={"id": 555, "account": {"login": "intel-org", "type": "Organization"}},
                )
            if path == "/app/installations/555/access_tokens":
                return httpx.Response(201, json={"token": "ghs_test", "expires_at": "2099-01-01T00:00:00Z"})
            if path == "/repos/intel-org/demo-vite":
                return httpx.Response(
                    200,
                    json={
                        "id": 2002,
                        "name": "demo-vite",
                        "full_name": "intel-org/demo-vite",
                        "owner": {"login": "intel-org"},
                        "default_branch": "main",
                        "clone_url": upstream.as_uri(),
                        "private": True,
                    },
                )
            return httpx.Response(404, json={"message": f"Not found: {path}"})

        gh = GitHubAppService(app_id="999", private_key_pem=priv_pem, transport=httpx.MockTransport(mock_handler))
        ws = WorkspaceService(workspace_root=ws_root)

        db_path = tmp / "phase3_test.db"
        engine = create_db_engine(f"sqlite:///{db_path}")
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

        with TestClient(app) as client:
            yield client, commit_sha
        engine.dispose()


def test_ast_analysis_component_graph_and_isolation(phase3_client) -> None:
    client, commit_sha = phase3_client

    reg_a = client.post(
        "/api/v1/auth/register",
        json={
            "email": "lead@intel.dev",
            "full_name": "Intel Lead",
            "password": "StrongPassword!123",
            "organization_name": "Intel Org",
        },
    ).json()
    headers_a = {"Authorization": f"Bearer {reg_a['access_token']}"}

    reg_b = client.post(
        "/api/v1/auth/register",
        json={
            "email": "outsider@other.dev",
            "full_name": "Other User",
            "password": "StrongPassword!123",
            "organization_name": "Other Org",
        },
    ).json()
    headers_b = {"Authorization": f"Bearer {reg_b['access_token']}"}

    project_id = client.post("/api/v1/projects", json={"name": "Vite Portal"}, headers=headers_a).json()["id"]
    conn_id = client.post(
        "/api/v1/integrations/github/connections", json={"installation_id": 555}, headers=headers_a
    ).json()["id"]
    repo_id = client.post(
        "/api/v1/repositories",
        json={
            "project_id": project_id,
            "integration_connection_id": conn_id,
            "owner": "intel-org",
            "name": "demo-vite",
        },
        headers=headers_a,
    ).json()["id"]

    snap = client.post(f"/api/v1/repositories/{repo_id}/snapshots", json={"branch": "main"}, headers=headers_a).json()
    snap_id = snap["id"]

    # Run real ts-morph AST analysis
    analysis = client.post(f"/api/v1/components/snapshots/{snap_id}/analyze", headers=headers_a)
    assert analysis.status_code == 200
    adata = analysis.json()
    assert adata["commit_sha"] == commit_sha
    assert adata["framework_metadata"]["framework"] == "react"
    assert adata["components_count"] == 3
    assert adata["dependencies_count"] == 3
    assert adata["tokens_count"] == 2

    # List components
    comps = client.get(f"/api/v1/components?snapshot_id={snap_id}", headers=headers_a).json()
    assert comps["total"] == 3
    by_name = {c["name"]: c for c in comps["items"]}
    assert "Sidebar" in by_name
    assert "Button" in by_name
    assert "DashboardPage" in by_name

    # Inspect shared Button component (used by both Sidebar and DashboardPage)
    button_detail = client.get(f"/api/v1/components/{by_name['Button']['id']}", headers=headers_a).json()
    assert button_detail["is_shared"] is True
    assert len(button_detail["usages"]) == 2
    assert button_detail["category"] == "reusable"

    # Inspect Sidebar details
    sidebar_detail = client.get(f"/api/v1/components/{by_name['Sidebar']['id']}", headers=headers_a).json()
    assert sidebar_detail["hooks"] == ["useState"]
    assert sidebar_detail["test_files"] == ["src/components/Sidebar.test.tsx"]
    assert len(sidebar_detail["dependencies"]) == 1
    assert sidebar_detail["dependencies"][0]["name"] == "Button"

    # Graph & tokens
    graph = client.get(f"/api/v1/components/snapshots/{snap_id}/graph", headers=headers_a).json()
    assert len(graph["nodes"]) == 3
    assert len(graph["edges"]) == 3

    tokens = client.get(f"/api/v1/components/snapshots/{snap_id}/tokens", headers=headers_a).json()
    assert len(tokens) == 2

    # Cross-tenant isolation check
    assert client.get(f"/api/v1/components/{by_name['Sidebar']['id']}", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/components/snapshots/{snap_id}/graph", headers=headers_b).status_code == 404
