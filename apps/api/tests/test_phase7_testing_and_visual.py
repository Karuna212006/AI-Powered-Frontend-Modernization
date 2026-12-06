import io
import subprocess
import tempfile
from collections.abc import Generator
from pathlib import Path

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
from app.modules.testing.runner import audit_jsx_accessibility
from app.modules.transformation.router import get_artifact_storage, get_sandbox_runner
from app.modules.visual.comparator import compute_pixel_diff_png


def _png_bytes(color: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (60, 60), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_accessibility_audit_and_pixel_diff_tolerance() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        (root / "Bad.tsx").write_text(
            "export function Bad() { return <div onClick={() => {}}><img src='a.png' /></div>; }\n",
            encoding="utf-8",
        )
        res_bad = audit_jsx_accessibility(root, ["Bad.tsx"])
        assert res_bad.status == "failed"
        assert res_bad.summary["issue_count"] == 2

        (root / "Good.tsx").write_text(
            "export function Good() { return <button type='button'><img src='a.png' alt='Icon' /></button>; }\n",
            encoding="utf-8",
        )
        res_good = audit_jsx_accessibility(root, ["Good.tsx"])
        assert res_good.status == "passed"

    base = _png_bytes((240, 240, 240))
    # Subpixel antialiasing delta (<= 12) is tolerated
    near = _png_bytes((244, 244, 244))
    ratio_near, _ = compute_pixel_diff_png(base, near)
    assert ratio_near == 0.0

    # Genuine visual difference (> 12) is flagged
    changed = _png_bytes((29, 78, 216))
    ratio_diff, diff_png = compute_pixel_diff_png(base, changed)
    assert ratio_diff == 1.0
    assert diff_png[:8] == b"\x89PNG\r\n\x1a\n"


@pytest.fixture()
def phase7_client() -> Generator[TestClient, None, None]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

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
            return httpx.Response(404, json={"message": "not found"})

        gh = GitHubAppService(app_id="321", private_key_pem=priv_pem, transport=httpx.MockTransport(gh_handler))
        ws = WorkspaceService(workspace_root=tmp / "workspaces")
        runner = SandboxRunner(workspace_root=tmp / "workspaces")
        storage = ArtifactStorageService(artifact_root=tmp / "artifacts")

        engine = create_db_engine(f"sqlite:///{tmp / 'phase7.db'}")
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


def test_testing_engine_visual_comparison_and_artifact_isolation(phase7_client: TestClient) -> None:
    reg_a = phase7_client.post(
        "/api/v1/auth/register",
        json={
            "email": "qa@acme.dev",
            "full_name": "QA Lead",
            "password": "StrongPassword!123",
            "organization_name": "Acme QA",
        },
    ).json()
    headers_a = {"Authorization": f"Bearer {reg_a['access_token']}"}

    reg_b = phase7_client.post(
        "/api/v1/auth/register",
        json={
            "email": "other@beta.dev",
            "full_name": "Other User",
            "password": "StrongPassword!123",
            "organization_name": "Beta Org",
        },
    ).json()
    headers_b = {"Authorization": f"Bearer {reg_b['access_token']}"}

    project_id = phase7_client.post("/api/v1/projects", json={"name": "QA Portal"}, headers=headers_a).json()["id"]
    conn_id = phase7_client.post(
        "/api/v1/integrations/github/connections", json={"installation_id": 321}, headers=headers_a
    ).json()["id"]
    repo_id = phase7_client.post(
        "/api/v1/repositories",
        json={"project_id": project_id, "integration_connection_id": conn_id, "owner": "acme", "name": "demo"},
        headers=headers_a,
    ).json()["id"]
    snap_id = phase7_client.post(
        f"/api/v1/repositories/{repo_id}/snapshots", json={"branch": "main"}, headers=headers_a
    ).json()["id"]
    phase7_client.post(f"/api/v1/components/snapshots/{snap_id}/analyze", headers=headers_a)

    cr_id = phase7_client.post(
        "/api/v1/requirements",
        json={
            "project_id": project_id,
            "snapshot_id": snap_id,
            "title": "Collapsible sidebar",
            "description": "Make Sidebar collapsible and mobile responsive while preserving existing functionality.",
            "target_component_names": ["Sidebar"],
        },
        headers=headers_a,
    ).json()["id"]
    phase7_client.post(f"/api/v1/transformations/{cr_id}/execute", json={}, headers=headers_a)

    # Run validation tests
    test_res = phase7_client.post(f"/api/v1/tests/{cr_id}/run", headers=headers_a)
    assert test_res.status_code == 200
    tdata = test_res.json()
    assert tdata["all_passed"] is True
    assert tdata["status"] == "Visual validation"
    assert len(tdata["runs"]) == 7
    a11y = next(r for r in tdata["runs"] if r["suite_type"] == "accessibility")
    assert a11y["status"] == "passed"

    # Run multi-viewport visual comparison
    vis_res = phase7_client.post(f"/api/v1/comparisons/{cr_id}/run", json={"threshold": 0.05}, headers=headers_a)
    assert vis_res.status_code == 200
    vdata = vis_res.json()
    assert vdata["status"] == "Awaiting review"
    assert len(vdata["comparisons"]) == 3
    viewports = {c["viewport"] for c in vdata["comparisons"]}
    assert viewports == {"desktop", "tablet", "mobile"}

    # Fetch PNG artifact with same tenant succeeds; cross-tenant fails 403
    diff_key = vdata["comparisons"][0]["diff_object_key"]
    art_ok = phase7_client.get("/api/v1/artifacts/content", params={"key": diff_key}, headers=headers_a)
    assert art_ok.status_code == 200
    assert art_ok.headers["content-type"] == "image/png"
    assert art_ok.content[:8] == b"\x89PNG\r\n\x1a\n"

    art_forbidden = phase7_client.get("/api/v1/artifacts/content", params={"key": diff_key}, headers=headers_b)
    assert art_forbidden.status_code == 403

    # Verify dashboard computes real 100.0% test_success_rate from executed accessibility suite
    dash = phase7_client.get("/api/v1/analytics/dashboard", headers=headers_a).json()
    assert dash["test_success_rate"] == 100.0
