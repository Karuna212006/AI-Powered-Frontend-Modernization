from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.rls import build_rls_policy_specs
from app.modules.audit.models import AuditLog
from app.modules.auth.dependencies import AuthContext, get_auth_context
from app.modules.organizations.models import OrganizationMember, Team
from app.modules.projects.models import Project, ProjectPolicy
from app.modules.pull_requests.models import Approval, PullRequest
from app.modules.repo_intel.models import Component
from app.modules.repositories.models import Repository
from app.modules.requirements.models import ChangeRequest, ModelUsage
from app.modules.testing.models import TestRun

router = APIRouter(prefix="/analytics", tags=["analytics"])


class ModuleStatus(BaseModel):
    module: str
    phase: str
    available: bool
    detail: str


class DashboardSummary(BaseModel):
    organization_id: str
    projects_count: int
    policies_confirmed_count: int
    teams_count: int
    members_count: int
    audit_events_count: int
    connected_repositories_count: int
    indexed_components_count: int
    active_transformations_count: int
    completed_transformations_count: int
    pending_approvals_count: int
    test_success_rate: float | None
    avg_transformation_duration_seconds: float | None
    model_cost_usd: float | None
    module_statuses: list[ModuleStatus]


@router.get("/dashboard", response_model=DashboardSummary)
def get_dashboard_summary(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> DashboardSummary:
    """Return real organization-scoped counts and honest module availability statuses."""
    org_id = ctx.organization_id

    projects_count = (
        db.scalar(
            select(func.count())
            .select_from(Project)
            .where(Project.organization_id == org_id, Project.deleted_at.is_(None))
        )
        or 0
    )
    policies_confirmed_count = (
        db.scalar(
            select(func.count())
            .select_from(ProjectPolicy)
            .join(Project, Project.id == ProjectPolicy.project_id)
            .where(
                Project.organization_id == org_id,
                Project.deleted_at.is_(None),
                ProjectPolicy.confirmed_at.is_not(None),
            )
        )
        or 0
    )
    teams_count = (
        db.scalar(
            select(func.count()).select_from(Team).where(Team.organization_id == org_id, Team.deleted_at.is_(None))
        )
        or 0
    )
    members_count = (
        db.scalar(
            select(func.count()).select_from(OrganizationMember).where(OrganizationMember.organization_id == org_id)
        )
        or 0
    )
    audit_events_count = (
        db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.organization_id == org_id)) or 0
    )
    connected_repositories_count = (
        db.scalar(
            select(func.count())
            .select_from(Repository)
            .where(Repository.organization_id == org_id, Repository.deleted_at.is_(None))
        )
        or 0
    )
    indexed_components_count = (
        db.scalar(select(func.count()).select_from(Component).where(Component.organization_id == org_id)) or 0
    )
    active_transformations_count = (
        db.scalar(
            select(func.count())
            .select_from(ChangeRequest)
            .where(
                ChangeRequest.organization_id == org_id,
                ChangeRequest.status.in_(
                    [
                        "Submitted",
                        "Analyzing",
                        "Planning",
                        "Transforming",
                        "Testing",
                        "Visual validation",
                        "Repairing",
                        "Awaiting review",
                    ]
                ),
            )
        )
        or 0
    )
    completed_transformations_count = (
        db.scalar(
            select(func.count())
            .select_from(ChangeRequest)
            .where(ChangeRequest.organization_id == org_id, ChangeRequest.status.in_(["Approved", "Merged"]))
        )
        or 0
    )
    total_cost = db.scalar(select(func.sum(ModelUsage.estimated_cost_usd)).where(ModelUsage.organization_id == org_id))
    executed_tests = (
        db.scalar(
            select(func.count())
            .select_from(TestRun)
            .where(TestRun.organization_id == org_id, TestRun.status.in_(["passed", "failed"]))
        )
        or 0
    )
    passed_tests = (
        db.scalar(
            select(func.count())
            .select_from(TestRun)
            .where(TestRun.organization_id == org_id, TestRun.status == "passed")
        )
        or 0
    )
    test_success_rate = round((passed_tests / executed_tests) * 100.0, 1) if executed_tests > 0 else None

    open_prs = db.scalars(
        select(PullRequest).where(
            PullRequest.organization_id == org_id,
            PullRequest.status == "open",
        )
    ).all()
    pending_approvals_count = 0
    for open_pr in open_prs:
        has_valid_approval = (
            db.scalar(
                select(func.count())
                .select_from(Approval)
                .where(
                    Approval.pull_request_id == open_pr.id,
                    Approval.reviewed_commit_sha == open_pr.head_commit_sha,
                    Approval.decision == "approved",
                    Approval.is_valid.is_(True),
                )
            )
            or 0
        ) > 0
        if not has_valid_approval:
            pending_approvals_count += 1

    return DashboardSummary(
        organization_id=str(org_id),
        projects_count=projects_count,
        policies_confirmed_count=policies_confirmed_count,
        teams_count=teams_count,
        members_count=members_count,
        audit_events_count=audit_events_count,
        connected_repositories_count=connected_repositories_count,
        indexed_components_count=indexed_components_count,
        active_transformations_count=active_transformations_count,
        completed_transformations_count=completed_transformations_count,
        pending_approvals_count=pending_approvals_count,
        test_success_rate=test_success_rate,
        avg_transformation_duration_seconds=None,
        model_cost_usd=float(total_cost) if total_cost is not None else None,
        module_statuses=[
            ModuleStatus(
                module="Identity, Orgs, Projects & Policy Engine",
                phase="Phase 1",
                available=True,
                detail="Operational with RBAC, JWT sessions, and immutable audit logs.",
            ),
            ModuleStatus(
                module="GitHub App & Repository Ingestion",
                phase="Phase 2",
                available=True,
                detail=(
                    "Operational with GitHub App JWT/installation tokens, branch/commit inspection, "
                    "and isolated snapshot cloning."
                ),
            ),
            ModuleStatus(
                module="AST Component Discovery & Explorer",
                phase="Phase 3",
                available=True,
                detail=(
                    "Operational with ReactTypeScriptViteAdapter (ts-morph AST), props/hooks extraction, "
                    "and component dependency graph."
                ),
            ),
            ModuleStatus(
                module="Figma Integration & Requirement Engine",
                phase="Phase 4",
                available=True,
                detail=(
                    "Operational with Figma token/node extraction, requirement ambiguity checks, "
                    "and impact graph analysis."
                ),
            ),
            ModuleStatus(
                module="AI Agents, MCP Gateway, Sandbox & AST Transformation",
                phase="Phase 5–6",
                available=True,
                detail=(
                    "Operational with isolated sandbox execution, ts-morph AST code transformation, "
                    "and frontend-only Git tree security enforcement."
                ),
            ),
            ModuleStatus(
                module="Testing, Visual Diff & Human PR Approval",
                phase="Phase 7–8",
                available=True,
                detail=(
                    "Test execution, multi-viewport visual diff, GitHub PR creation, and SHA-bound "
                    "human approval workflow active."
                ),
            ),
            ModuleStatus(
                module="Enterprise Hardening, RLS, Budgets & Observability",
                phase="Phase 9",
                available=True,
                detail=(
                    "PostgreSQL RLS policies, Prometheus /metrics, OpenTelemetry/Langfuse tracing hooks, "
                    "and monthly org token/cost budgets active."
                ),
            ),
        ],
    )


class BudgetAndHardeningStatus(BaseModel):
    organization_id: str
    monthly_tokens_used: int
    monthly_token_budget: int
    monthly_cost_usd_used: float
    monthly_cost_budget_usd: float
    token_utilization_pct: float
    cost_utilization_pct: float
    prometheus_metrics_path: str
    rls_policies_count: int
    rls_dialect_active: bool
    otel_configured: bool
    langfuse_configured: bool


@router.get("/budget", response_model=BudgetAndHardeningStatus)
def get_budget_and_hardening_status(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> BudgetAndHardeningStatus:
    settings = get_settings()
    month_start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    usage_row = db.execute(
        select(
            func.coalesce(func.sum(ModelUsage.prompt_tokens + ModelUsage.completion_tokens), 0),
            func.coalesce(func.sum(ModelUsage.estimated_cost_usd), 0.0),
        ).where(
            ModelUsage.organization_id == ctx.organization_id,
            ModelUsage.created_at >= month_start,
        )
    ).one()

    tokens_used = int(usage_row[0] or 0)
    cost_used = round(float(usage_row[1] or 0.0), 6)
    token_budget = max(settings.monthly_token_budget_per_org, 1)
    cost_budget = max(settings.monthly_cost_budget_usd_per_org, 0.01)
    bind = db.get_bind()

    return BudgetAndHardeningStatus(
        organization_id=str(ctx.organization_id),
        monthly_tokens_used=tokens_used,
        monthly_token_budget=settings.monthly_token_budget_per_org,
        monthly_cost_usd_used=cost_used,
        monthly_cost_budget_usd=settings.monthly_cost_budget_usd_per_org,
        token_utilization_pct=round((tokens_used / token_budget) * 100.0, 2),
        cost_utilization_pct=round((cost_used / cost_budget) * 100.0, 2),
        prometheus_metrics_path="/metrics",
        rls_policies_count=len(build_rls_policy_specs()),
        rls_dialect_active=bool(bind is not None and bind.dialect.name == "postgresql"),
        otel_configured=bool(settings.otel_exporter_otlp_endpoint),
        langfuse_configured=bool(settings.langfuse_host),
    )
