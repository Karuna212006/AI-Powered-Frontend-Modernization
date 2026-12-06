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
from app.modules.figma.figma_client import FigmaClient, decrypt_figma_token, encrypt_figma_token
from app.modules.figma.router import get_figma_client
from app.modules.integrations.github_client import GitHubAppService
from app.modules.integrations.router import get_github_service
from app.modules.repositories.router import get_workspace_service
from app.modules.repositories.workspace_service import WorkspaceService


def _create_sample_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test Author"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.email", "test@acme.dev"], cwd=repo_dir, check=True)
    (repo_dir / "package.json").write_text(
        '{"name":"demo-app","dependencies":{"react":"^18.3.1"},"devDependencies":{"typescript":"^5.6.3","vite":"^5.4.0"}}',
        encoding="utf-8",
    )
    (repo_dir / "src" / "components").mkdir(parents=True, exist_ok=True)
    (repo_dir / "src" / "pages").mkdir(parents=True, exist_ok=True)
    (repo_dir / "src" / "components" / "Button.tsx").write_text(
        "export function Button({ label }: { label: string }) { return <button>{label}</button>; }\n",
        encoding="utf-8",
    )
    (repo_dir / "src" / "components" / "Sidebar.tsx").write_text(
        'import { Button } from "./Button";\n'
        "export interface SidebarProps { title: string; }\n"
        "export function Sidebar({ title }: SidebarProps) {\n"
        "  return <aside>{title}<Button label='Collapse' /></aside>;\n"
        "}\n",
        encoding="utf-8",
    )
    (repo_dir / "src" / "pages" / "DashboardPage.tsx").write_text(
        'import { Sidebar } from "../components/Sidebar";\n'
        "export default function DashboardPage() { return <main><Sidebar title='Home' /></main>; }\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo_dir, check=True, capture_output=True)


@pytest.fixture()
def phase45_client() -> Generator[TestClient, None, None]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        upstream = tmp / "sample-repo"
        _create_sample_repo(upstream)

        def gh_handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/app/installations/777":
                return httpx.Response(200, json={"id": 777, "account": {"login": "acme", "type": "Organization"}})
            if path == "/app/installations/777/access_tokens":
                return httpx.Response(201, json={"token": "ghs_ok", "expires_at": "2099-01-01T00:00:00Z"})
            if path == "/repos/acme/demo-app":
                return httpx.Response(
                    200,
                    json={
                        "id": 3003,
                        "name": "demo-app",
                        "full_name": "acme/demo-app",
                        "owner": {"login": "acme"},
                        "default_branch": "main",
                        "clone_url": upstream.as_uri(),
                        "private": True,
                    },
                )
            return httpx.Response(404, json={"message": "not found"})

        def figma_handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/v1/me":
                return httpx.Response(200, json={"handle": "Acme Designer", "email": "design@acme.dev"})
            if path == "/v1/files/figKey123":
                return httpx.Response(
                    200,
                    json={
                        "name": "Enterprise Dashboard Kit",
                        "document": {
                            "id": "0:0",
                            "name": "Document",
                            "type": "DOCUMENT",
                            "children": [
                                {
                                    "id": "1:10",
                                    "name": "Sidebar",
                                    "type": "FRAME",
                                    "layoutMode": "VERTICAL",
                                    "itemSpacing": 12,
                                    "paddingLeft": 16,
                                    "fills": [{"type": "SOLID", "color": {"r": 0.11, "g": 0.31, "b": 0.85}}],
                                    "children": [
                                        {
                                            "id": "1:11",
                                            "name": "MysteryBanner",
                                            "type": "COMPONENT",
                                            "style": {"fontFamily": "Inter", "fontSize": 14, "fontWeight": 600},
                                        }
                                    ],
                                }
                            ],
                        },
                    },
                )
            if path == "/v1/files/figKey123/nodes":
                return httpx.Response(
                    200,
                    json={
                        "nodes": {
                            "1:10": {
                                "document": {
                                    "id": "1:10",
                                    "name": "Sidebar",
                                    "type": "FRAME",
                                    "layoutMode": "VERTICAL",
                                    "itemSpacing": 12,
                                    "paddingLeft": 16,
                                    "fills": [{"type": "SOLID", "color": {"r": 0.11, "g": 0.31, "b": 0.85}}],
                                    "children": [
                                        {
                                            "id": "1:11",
                                            "name": "MysteryBanner",
                                            "type": "COMPONENT",
                                            "style": {"fontFamily": "Inter", "fontSize": 14, "fontWeight": 600},
                                        }
                                    ],
                                }
                            }
                        }
                    },
                )
            if path == "/v1/images/figKey123":
                return httpx.Response(200, json={"images": {"1:10": "https://figma.example.com/sidebar.png"}})
            return httpx.Response(404, json={"err": "not found"})

        gh = GitHubAppService(app_id="777", private_key_pem=priv_pem, transport=httpx.MockTransport(gh_handler))
        figma = FigmaClient(transport=httpx.MockTransport(figma_handler))
        ws = WorkspaceService(workspace_root=tmp / "workspaces")

        engine = create_db_engine(f"sqlite:///{tmp / 'phase45.db'}")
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
        app.dependency_overrides[get_figma_client] = lambda: figma
        app.dependency_overrides[get_workspace_service] = lambda: ws

        with TestClient(app) as client:
            yield client
        engine.dispose()


def test_figma_token_encryption_roundtrip() -> None:
    enc = encrypt_figma_token("figd_secret_token_value")
    assert enc != "figd_secret_token_value"
    assert decrypt_figma_token(enc) == "figd_secret_token_value"


def test_figma_extraction_requirement_impact_planning_and_mcp(phase45_client: TestClient) -> None:
    reg = phase45_client.post(
        "/api/v1/auth/register",
        json={
            "email": "architect@acme.dev",
            "full_name": "Principal Architect",
            "password": "StrongPassword!123",
            "organization_name": "Acme Corp",
        },
    ).json()
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    project_id = phase45_client.post("/api/v1/projects", json={"name": "Dashboard UI"}, headers=headers).json()["id"]
    conn_id = phase45_client.post(
        "/api/v1/integrations/github/connections", json={"installation_id": 777}, headers=headers
    ).json()["id"]
    repo_id = phase45_client.post(
        "/api/v1/repositories",
        json={
            "project_id": project_id,
            "integration_connection_id": conn_id,
            "owner": "acme",
            "name": "demo-app",
        },
        headers=headers,
    ).json()["id"]
    snap_id = phase45_client.post(
        f"/api/v1/repositories/{repo_id}/snapshots", json={"branch": "main"}, headers=headers
    ).json()["id"]
    phase45_client.post(f"/api/v1/components/snapshots/{snap_id}/analyze", headers=headers)

    # Connect Figma and extract node spec
    fig_conn = phase45_client.post(
        "/api/v1/figma/connections",
        json={"access_token": "figd_test_access_token_12345"},
        headers=headers,
    )
    assert fig_conn.status_code == 201
    fig_conn_id = fig_conn.json()["id"]
    assert "encrypted_token" not in fig_conn.json()

    fig_ref = phase45_client.post(
        "/api/v1/figma/references",
        json={
            "project_id": project_id,
            "figma_connection_id": fig_conn_id,
            "file_key": "figKey123",
            "node_id": "1:10",
            "snapshot_id": snap_id,
        },
        headers=headers,
    )
    assert fig_ref.status_code == 201
    ref_data = fig_ref.json()
    assert ref_data["screenshot_url"] == "https://figma.example.com/sidebar.png"
    assert len(ref_data["extracted_spec"]["colors"]) == 1
    assert any(m["component_name"] == "Sidebar" and m["confidence"] == "high" for m in ref_data["mapped_components"])
    assert any("MysteryBanner" in u for u in ref_data["extracted_spec"]["uncertainties"])

    # Submit valid frontend transformation request
    cr = phase45_client.post(
        "/api/v1/requirements",
        json={
            "project_id": project_id,
            "snapshot_id": snap_id,
            "figma_reference_id": ref_data["id"],
            "title": "Redesign dashboard sidebar",
            "description": (
                "Make the existing dashboard sidebar collapsible, improve spacing, "
                "and support mobile responsiveness."
            ),
            "target_component_names": ["Sidebar"],
            "acceptance_criteria": ["Works on desktop and mobile", "Existing navigation remains functional"],
            "constraints": ["Preserve existing route permissions"],
        },
        headers=headers,
    )
    assert cr.status_code == 201
    cr_data = cr.json()
    assert cr_data["status"] == "Planning"
    assert cr_data["clarification_needed"] is False
    assert cr_data["impact_analysis"]["blast_radius_count"] == 3
    assert cr_data["impact_analysis"]["upstream_consumers"][0]["name"] == "DashboardPage"
    assert cr_data["impact_analysis"]["downstream_dependencies"][0]["name"] == "Button"
    assert cr_data["plans"][0]["policy_validated"] is True
    assert len(cr_data["jobs"]) == 4

    # Submit out-of-scope backend/SQL request -> must be blocked
    bad_cr = phase45_client.post(
        "/api/v1/requirements",
        json={
            "project_id": project_id,
            "snapshot_id": snap_id,
            "title": "Modify database schema",
            "description": "Modify SQL database schema and add a backend API endpoint for Sidebar.",
            "target_component_names": ["Sidebar"],
        },
        headers=headers,
    )
    assert bad_cr.status_code == 201
    assert bad_cr.json()["status"] == "Failed"
    assert bad_cr.json()["plans"][0]["policy_validated"] is False

    # Verify MCP catalog, 8 specialized agents, and controlled path validation tool
    tools = phase45_client.get("/api/v1/mcp/tools", headers=headers)
    assert tools.status_code == 200
    assert len(tools.json()) >= 40

    agents = phase45_client.get("/api/v1/mcp/agents", headers=headers)
    assert agents.status_code == 200
    assert len(agents.json()) == 8

    path_check = phase45_client.post(
        "/api/v1/mcp/invoke",
        json={
            "server": "transformation",
            "tool_name": "validate_paths",
            "project_id": project_id,
            "arguments": {"paths": ["src/components/Sidebar.tsx", "backend/app/main.py"]},
        },
        headers=headers,
    )
    assert path_check.status_code == 200
    assert path_check.json()["output"]["allowed"] is False
    assert any("backend/app/main.py" in v for v in path_check.json()["output"]["violations"])
