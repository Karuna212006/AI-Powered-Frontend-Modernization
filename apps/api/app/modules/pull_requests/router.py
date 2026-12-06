import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.observability import get_observability
from app.core.security import Role
from app.modules.agents.specialists import AgentId
from app.modules.audit.router import record_audit_log
from app.modules.auth.dependencies import AuthContext, get_auth_context
from app.modules.integrations.github_client import GitHubAppService, GitHubIntegrationError
from app.modules.integrations.models import IntegrationConnection
from app.modules.integrations.router import get_github_service
from app.modules.projects.router import get_authorized_project
from app.modules.pull_requests.models import Approval, PullRequest
from app.modules.pull_requests.pr_service import build_review_and_reporting_evidence
from app.modules.pull_requests.schemas import (
    ApprovalCreateRequest,
    ApprovalRead,
    FileChangeEvidenceRead,
    PullRequestCreateRequest,
    PullRequestDetailRead,
    PullRequestRead,
    PullRequestSyncResponse,
    RemoteReviewComment,
    TestEvidenceRead,
    VisualEvidenceRead,
)
from app.modules.repositories.models import Repository, RepositorySnapshot
from app.modules.repositories.router import get_workspace_service
from app.modules.repositories.workspace_service import WorkspaceError, WorkspaceService
from app.modules.requirements.models import ChangeRequest, ExecutionJob, TransformationCycle, WorkflowEvent
from app.modules.testing.models import TestRun
from app.modules.transformation.models import FileChange, SecurityEvent
from app.modules.visual.models import VisualComparison

router = APIRouter(prefix="/pull-requests", tags=["pull-requests"])

APPROVAL_ELIGIBLE_ROLES: frozenset[Role] = frozenset(
    {
        Role.REVIEWER,
        Role.PROJECT_ADMIN,
        Role.ORGANIZATION_ADMIN,
        Role.ORGANIZATION_OWNER,
    }
)


def _resolve_repo_and_connection(
    db: Session,
    *,
    organization_id: uuid.UUID,
    repository_id: uuid.UUID,
) -> tuple[Repository, IntegrationConnection]:
    repo = db.scalar(
        select(Repository).where(
            Repository.id == repository_id,
            Repository.organization_id == organization_id,
            Repository.deleted_at.is_(None),
        )
    )
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    connection: IntegrationConnection | None = None
    if repo.integration_connection_id:
        connection = db.scalar(
            select(IntegrationConnection).where(
                IntegrationConnection.id == repo.integration_connection_id,
                IntegrationConnection.organization_id == organization_id,
                IntegrationConnection.deleted_at.is_(None),
            )
        )
    if not connection:
        connection = db.scalar(
            select(IntegrationConnection)
            .where(
                IntegrationConnection.organization_id == organization_id,
                IntegrationConnection.provider == "github",
                IntegrationConnection.deleted_at.is_(None),
            )
            .order_by(IntegrationConnection.created_at.desc())
        )
    if not connection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Active GitHub App installation connection is required for pull requests.",
        )
    return repo, connection


def _load_authorized_pr(
    db: Session,
    ctx: AuthContext,
    pr_id: uuid.UUID,
    min_role: Role = Role.VIEWER,
) -> tuple[PullRequest, Role]:
    pr = db.scalar(
        select(PullRequest)
        .options(selectinload(PullRequest.approvals))
        .where(
            PullRequest.id == pr_id,
            PullRequest.organization_id == ctx.organization_id,
        )
    )
    if not pr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pull request not found")
    _, role = get_authorized_project(db, ctx, pr.project_id, min_role)
    return pr, role


@router.get("", response_model=list[PullRequestRead])
def list_pull_requests(
    project_id: uuid.UUID | None = Query(default=None),
    change_request_id: uuid.UUID | None = Query(default=None),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[PullRequestRead]:
    stmt = (
        select(PullRequest)
        .options(selectinload(PullRequest.approvals))
        .where(PullRequest.organization_id == ctx.organization_id)
    )
    if project_id:
        get_authorized_project(db, ctx, project_id, Role.VIEWER)
        stmt = stmt.where(PullRequest.project_id == project_id)
    if change_request_id:
        stmt = stmt.where(PullRequest.change_request_id == change_request_id)

    rows = db.scalars(stmt.order_by(PullRequest.created_at.desc())).all()
    authorized_rows: list[PullRequest] = []
    for pr in rows:
        try:
            get_authorized_project(db, ctx, pr.project_id, Role.VIEWER)
            authorized_rows.append(pr)
        except HTTPException:
            continue
    return [PullRequestRead.model_validate(pr) for pr in authorized_rows]


@router.post("/{change_request_id}/create", response_model=PullRequestRead, status_code=status.HTTP_201_CREATED)
def create_pull_request(
    change_request_id: uuid.UUID,
    payload: PullRequestCreateRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    github_service: GitHubAppService = Depends(get_github_service),
    workspace_service: WorkspaceService = Depends(get_workspace_service),
) -> PullRequestRead:
    if not github_service.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GitHub App credentials are not configured.",
        )

    cr = db.scalar(
        select(ChangeRequest).where(
            ChangeRequest.id == change_request_id,
            ChangeRequest.organization_id == ctx.organization_id,
        )
    )
    if not cr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change request not found")

    get_authorized_project(db, ctx, cr.project_id, Role.DEVELOPER)

    if not cr.snapshot_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Change request must be linked to a repository snapshot before creating a pull request.",
        )
    snapshot = db.scalar(
        select(RepositorySnapshot).where(
            RepositorySnapshot.id == cr.snapshot_id,
            RepositorySnapshot.organization_id == ctx.organization_id,
        )
    )
    if not snapshot:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository snapshot not found")

    repo, connection = _resolve_repo_and_connection(
        db,
        organization_id=ctx.organization_id,
        repository_id=snapshot.repository_id,
    )

    cycles = list(
        db.scalars(
            select(TransformationCycle)
            .where(TransformationCycle.change_request_id == cr.id)
            .order_by(TransformationCycle.cycle_number.asc())
        ).all()
    )
    if not cycles:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Execute at least one transformation cycle before creating a pull request.",
        )
    latest_cycle = cycles[-1]

    security_events = list(
        db.scalars(
            select(SecurityEvent).where(
                SecurityEvent.change_request_id == cr.id,
                SecurityEvent.organization_id == ctx.organization_id,
            )
        ).all()
    )
    file_changes = list(
        db.scalars(
            select(FileChange).where(FileChange.cycle_id == latest_cycle.id).order_by(FileChange.file_path.asc())
        ).all()
    )
    if security_events or any(fc.policy_status != "allowed" for fc in file_changes):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pull request blocked: resolve frontend-only security policy violations first.",
        )
    if not file_changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No transformed file changes recorded in the latest cycle.",
        )

    exec_job = db.scalar(
        select(ExecutionJob)
        .where(
            ExecutionJob.cycle_id == latest_cycle.id,
            ExecutionJob.agent_name == AgentId.CODE_TRANSFORMATION.value,
            ExecutionJob.status == "completed",
        )
        .order_by(ExecutionJob.created_at.desc())
    )
    if not exec_job:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Latest transformation cycle has no completed sandbox execution.",
        )

    summary = exec_job.output_summary or {}
    sandbox_repo_path = str(summary.get("sandbox_repo_path") or "")
    branch_name = str(summary.get("branch_name") or "")
    head_commit_sha = str(summary.get("commit_sha") or "")
    if not sandbox_repo_path or not branch_name or not head_commit_sha:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Sandbox execution metadata is incomplete (missing branch or commit SHA).",
        )

    test_runs = list(
        db.scalars(select(TestRun).where(TestRun.cycle_id == latest_cycle.id).order_by(TestRun.created_at.asc())).all()
    )
    visual_comparisons = list(
        db.scalars(
            select(VisualComparison)
            .where(VisualComparison.cycle_id == latest_cycle.id)
            .order_by(VisualComparison.viewport.asc())
        ).all()
    )

    base_branch = payload.base_branch or repo.default_branch
    base_commit_sha = cr.base_commit_sha or snapshot.commit_sha
    started_at = datetime.now(UTC)

    evidence = build_review_and_reporting_evidence(
        change_request=cr,
        cycles=cycles,
        file_changes=file_changes,
        test_runs=test_runs,
        visual_comparisons=visual_comparisons,
        security_events=security_events,
        base_branch=base_branch,
        branch_name=branch_name,
        base_commit_sha=base_commit_sha,
        head_commit_sha=head_commit_sha,
        custom_title=payload.title,
    )

    try:
        auth_header = github_service.build_git_auth_header(connection.installation_id)
        workspace_service.push_branch(sandbox_repo_path, branch_name, auth_header=auth_header)
        gh_pr = github_service.create_pull_request(
            connection.installation_id,
            repo.owner,
            repo.name,
            title=evidence.title,
            body=evidence.markdown_body,
            head=branch_name,
            base=base_branch,
        )
    except (WorkspaceError, GitHubIntegrationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to push branch or create GitHub pull request: {exc}",
        ) from exc

    pr_number = int(gh_pr["number"])
    pr_url = str(gh_pr["html_url"])
    remote_head_sha = str((gh_pr.get("head") or {}).get("sha") or head_commit_sha)
    remote_state = str(gh_pr.get("state") or "open")
    mergeable_state = str(gh_pr.get("mergeable_state") or "unknown")

    pr = PullRequest(
        organization_id=ctx.organization_id,
        project_id=cr.project_id,
        change_request_id=cr.id,
        repository_id=repo.id,
        pr_number=pr_number,
        title=evidence.title,
        description=evidence.markdown_body,
        branch_name=branch_name,
        base_branch=base_branch,
        base_commit_sha=base_commit_sha,
        head_commit_sha=remote_head_sha,
        url=pr_url,
        status=remote_state,
        mergeable_state=mergeable_state,
        changed_files_summary=evidence.changed_files_summary,
        test_summary=evidence.test_summary,
        visual_summary=evidence.visual_summary,
        risk_assessment=evidence.risk_assessment,
    )
    db.add(pr)
    db.flush()

    cr.status = "Awaiting review"
    db.add(
        ExecutionJob(
            cycle_id=latest_cycle.id,
            agent_name=AgentId.REVIEW_REPORTING.value,
            status="completed",
            output_summary={
                "pull_request_id": str(pr.id),
                "pr_number": pr.pr_number,
                "branch_name": pr.branch_name,
                "head_commit_sha": pr.head_commit_sha,
                "risk_assessment": pr.risk_assessment,
            },
            started_at=started_at,
            finished_at=datetime.now(UTC),
        )
    )
    db.add(
        WorkflowEvent(
            change_request_id=cr.id,
            event_type="pull_request.created",
            payload_json={
                "pull_request_id": str(pr.id),
                "pr_number": pr.pr_number,
                "head_commit_sha": pr.head_commit_sha,
                "url": pr.url,
            },
            created_at=datetime.now(UTC),
        )
    )
    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=cr.project_id,
        actor_user_id=ctx.user.id,
        action="pull_request.create",
        resource_type="pull_request",
        resource_id=str(pr.id),
        metadata={
            "change_request_id": str(cr.id),
            "pr_number": pr.pr_number,
            "branch_name": pr.branch_name,
            "head_commit_sha": pr.head_commit_sha,
        },
    )
    db.commit()
    db.refresh(pr)
    return PullRequestRead.model_validate(pr)


@router.get("/{pr_id}", response_model=PullRequestDetailRead)
def get_pull_request(
    pr_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> PullRequestDetailRead:
    pr, _ = _load_authorized_pr(db, ctx, pr_id, Role.VIEWER)
    cycles = list(
        db.scalars(
            select(TransformationCycle)
            .where(TransformationCycle.change_request_id == pr.change_request_id)
            .order_by(TransformationCycle.cycle_number.asc())
        ).all()
    )
    latest_cycle_id = cycles[-1].id if cycles else None

    file_changes: list[FileChange] = []
    test_runs: list[TestRun] = []
    visual_comparisons: list[VisualComparison] = []
    if latest_cycle_id:
        file_changes = list(
            db.scalars(
                select(FileChange).where(FileChange.cycle_id == latest_cycle_id).order_by(FileChange.file_path.asc())
            ).all()
        )
        test_runs = list(
            db.scalars(
                select(TestRun).where(TestRun.cycle_id == latest_cycle_id).order_by(TestRun.created_at.asc())
            ).all()
        )
        visual_comparisons = list(
            db.scalars(
                select(VisualComparison)
                .where(VisualComparison.cycle_id == latest_cycle_id)
                .order_by(VisualComparison.viewport.asc())
            ).all()
        )

    base_data = PullRequestRead.model_validate(pr).model_dump()
    return PullRequestDetailRead(
        **base_data,
        file_changes=[FileChangeEvidenceRead.model_validate(fc) for fc in file_changes],
        test_runs=[TestEvidenceRead.model_validate(tr) for tr in test_runs],
        visual_comparisons=[VisualEvidenceRead.model_validate(vc) for vc in visual_comparisons],
    )


@router.post("/{pr_id}/review", response_model=ApprovalRead, status_code=status.HTTP_201_CREATED)
def submit_human_review(
    pr_id: uuid.UUID,
    payload: ApprovalCreateRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ApprovalRead:
    pr, role = _load_authorized_pr(db, ctx, pr_id, Role.REVIEWER)
    if role not in APPROVAL_ELIGIBLE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reviewer or admin role required to record human PR decisions (developers cannot self-approve).",
        )
    if pr.status == "merged":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pull request is already merged.",
        )

    approval = Approval(
        organization_id=ctx.organization_id,
        project_id=pr.project_id,
        pull_request_id=pr.id,
        change_request_id=pr.change_request_id,
        reviewer_user_id=ctx.user.id,
        reviewed_commit_sha=pr.head_commit_sha,
        decision=payload.decision,
        comment=payload.comment,
        is_valid=True,
    )
    db.add(approval)
    db.flush()

    cr = db.scalar(select(ChangeRequest).where(ChangeRequest.id == pr.change_request_id))
    if cr:
        if payload.decision == "approved":
            cr.status = "Approved"
        elif payload.decision == "changes_requested":
            cr.status = "Changes requested"
        elif payload.decision == "rejected":
            cr.status = "Rejected"

    db.add(
        WorkflowEvent(
            change_request_id=pr.change_request_id,
            event_type="pull_request.reviewed",
            payload_json={
                "pull_request_id": str(pr.id),
                "approval_id": str(approval.id),
                "decision": payload.decision,
                "reviewed_commit_sha": pr.head_commit_sha,
                "reviewer_user_id": str(ctx.user.id),
            },
            created_at=datetime.now(UTC),
        )
    )
    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=pr.project_id,
        actor_user_id=ctx.user.id,
        action=f"pull_request.{payload.decision}",
        resource_type="approval",
        resource_id=str(approval.id),
        metadata={
            "pull_request_id": str(pr.id),
            "pr_number": pr.pr_number,
            "reviewed_commit_sha": pr.head_commit_sha,
            "automatic_merge": False,
        },
    )
    db.commit()
    db.refresh(approval)
    get_observability().record_pr_review(payload.decision)
    return ApprovalRead.model_validate(approval)


@router.post("/{pr_id}/sync", response_model=PullRequestSyncResponse)
def sync_pull_request(
    pr_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    github_service: GitHubAppService = Depends(get_github_service),
) -> PullRequestSyncResponse:
    if not github_service.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GitHub App credentials are not configured.",
        )

    pr, _ = _load_authorized_pr(db, ctx, pr_id, Role.VIEWER)
    repo, connection = _resolve_repo_and_connection(
        db,
        organization_id=ctx.organization_id,
        repository_id=pr.repository_id,
    )

    try:
        remote_pr = github_service.get_pull_request(connection.installation_id, repo.owner, repo.name, pr.pr_number)
        raw_comments = github_service.list_pull_request_review_comments(
            connection.installation_id, repo.owner, repo.name, pr.pr_number
        )
    except GitHubIntegrationError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"GitHub PR synchronization failed: {exc}",
        ) from exc

    invalidated_count = 0
    remote_head_sha = str((remote_pr.get("head") or {}).get("sha") or pr.head_commit_sha)
    if remote_head_sha != pr.head_commit_sha:
        pr.head_commit_sha = remote_head_sha
        for appr in pr.approvals:
            if appr.is_valid and appr.reviewed_commit_sha != remote_head_sha:
                appr.is_valid = False
                invalidated_count += 1

    merged_flag = bool(remote_pr.get("merged"))
    remote_state = str(remote_pr.get("state") or pr.status)
    pr.status = "merged" if merged_flag else remote_state
    pr.mergeable_state = str(remote_pr.get("mergeable_state") or pr.mergeable_state)

    cr = db.scalar(select(ChangeRequest).where(ChangeRequest.id == pr.change_request_id))
    if cr:
        if merged_flag:
            cr.status = "Merged"
        elif invalidated_count > 0 and cr.status == "Approved":
            cr.status = "Awaiting review"

    comments = [
        RemoteReviewComment(
            id=int(item["id"]),
            author=((item.get("user") or {}).get("login") if isinstance(item.get("user"), dict) else None),
            body=str(item.get("body") or ""),
            path=str(item["path"]) if item.get("path") else None,
            commit_id=str(item["commit_id"]) if item.get("commit_id") else None,
            created_at=str(item["created_at"]) if item.get("created_at") else None,
        )
        for item in raw_comments
    ]

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=pr.project_id,
        actor_user_id=ctx.user.id,
        action="pull_request.sync",
        resource_type="pull_request",
        resource_id=str(pr.id),
        metadata={
            "pr_number": pr.pr_number,
            "status": pr.status,
            "mergeable_state": pr.mergeable_state,
            "head_commit_sha": pr.head_commit_sha,
            "invalidated_approvals_count": invalidated_count,
        },
    )
    db.commit()
    db.refresh(pr)
    return PullRequestSyncResponse(
        pull_request=PullRequestRead.model_validate(pr),
        invalidated_approvals_count=invalidated_count,
        review_comments=comments,
    )
