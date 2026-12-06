import tempfile
from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import create_db_engine, get_db
from app.core.models import Base
from app.core.rls import build_rls_enable_statements, build_rls_policy_specs
from app.main import create_app
from app.modules.agents.llm_gateway import BudgetExceededError, LLMGateway
from app.modules.requirements.models import ModelUsage


@pytest.fixture()
def phase9_client() -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        engine = create_db_engine(f"sqlite:///{tmp / 'phase9.db'}")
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
        with TestClient(app) as client:
            yield client, TestingSession
        engine.dispose()


def test_rls_policies_match_sqlalchemy_schema() -> None:
    specs = build_rls_policy_specs()
    assert len(specs) == 22

    for spec in specs:
        table = Base.metadata.tables.get(spec.table_name)
        assert table is not None, f"RLS table missing in metadata: {spec.table_name}"
        has_org_id = "organization_id" in table.c
        has_snapshot_id = "snapshot_id" in table.c
        assert has_org_id or has_snapshot_id, f"Table {spec.table_name} lacks tenant key"

    statements = build_rls_enable_statements()
    joined = "\n".join(statements)
    assert "ENABLE ROW LEVEL SECURITY;" in joined
    assert "FORCE ROW LEVEL SECURITY;" in joined
    assert "app.current_organization_id" in joined


def test_metrics_budget_enforcement_and_hardening_status(
    phase9_client: tuple[TestClient, sessionmaker[Session]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, SessionCls = phase9_client

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "hardening@acme.dev",
            "full_name": "SRE Owner",
            "password": "StrongPassword!123",
            "organization_name": "Acme Hardened",
        },
    )
    assert reg.status_code == 201
    reg_data = reg.json()
    org_id = reg_data["active_organization_id"]
    headers = {"Authorization": f"Bearer {reg_data['access_token']}"}

    # Health & trace headers
    health_res = client.get("/health")
    assert health_res.status_code == 200
    assert health_res.headers.get("X-Request-Id")
    assert health_res.headers.get("X-Trace-Id")

    # Dashboard includes Phase 9 ModuleStatus & budget endpoint returns metrics
    dash = client.get("/api/v1/analytics/dashboard", headers=headers)
    assert dash.status_code == 200
    assert any(m["phase"] == "Phase 9" and m["available"] is True for m in dash.json()["module_statuses"])

    budget_before = client.get("/api/v1/analytics/budget", headers=headers)
    assert budget_before.status_code == 200
    bdata = budget_before.json()
    assert bdata["rls_policies_count"] == 22
    assert bdata["prometheus_metrics_path"] == "/metrics"

    # LLMGateway enforces monthly org cost/token budget gates
    monkeypatch.setenv("LITELLM_API_BASE", "http://mock-llm.local/v1")
    monkeypatch.setenv("MONTHLY_TOKEN_BUDGET_PER_ORG", "500")
    monkeypatch.setenv("MONTHLY_COST_BUDGET_USD_PER_ORG", "0.50")
    get_settings.cache_clear()
    try:

        def llm_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": '{"ok": true}'}}],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 80},
                },
            )

        gw = LLMGateway(transport=httpx.MockTransport(llm_handler))
        import uuid

        org_uuid = uuid.UUID(org_id)
        with SessionCls() as db:
            project_id = uuid.UUID(
                client.post("/api/v1/projects", json={"name": "Budget App"}, headers=headers).json()["id"]
            )
            res = gw.chat_json(
                db=db,
                organization_id=org_uuid,
                project_id=project_id,
                change_request_id=None,
                system_prompt="Return JSON.",
                user_prompt="Test",
            )
            assert res is not None
            db.commit()

            # Insert usage pushing org over monthly token quota
            db.add(
                ModelUsage(
                    organization_id=org_uuid,
                    project_id=project_id,
                    change_request_id=None,
                    provider="litellm",
                    model_name="gpt-4o-mini",
                    prompt_tokens=400,
                    completion_tokens=200,
                    estimated_cost_usd=0.01,
                    created_at=datetime.now(UTC),
                )
            )
            db.commit()

            with pytest.raises(BudgetExceededError):
                gw.chat_json(
                    db=db,
                    organization_id=org_uuid,
                    project_id=project_id,
                    change_request_id=None,
                    system_prompt="Return JSON.",
                    user_prompt="Should fail",
                )
    finally:
        get_settings.cache_clear()

    # Prometheus /metrics endpoint exposes HTTP & LLM counters + budget rejection metric
    metrics_res = client.get("/metrics")
    assert metrics_res.status_code == 200
    assert "text/plain" in metrics_res.headers["content-type"]
    body = metrics_res.text
    assert "eftp_http_requests_total" in body
    assert "eftp_http_request_duration_seconds_bucket" in body
    assert "eftp_llm_tokens_total" in body
    assert "eftp_llm_budget_rejections_total 1" in body
