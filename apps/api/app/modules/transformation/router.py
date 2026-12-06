import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.observability import get_observability
from app.core.schemas import PaginatedResponse
from app.core.security import Role
from app.core.storage import ArtifactStorageService
from app.modules.agents.specialists import AgentId
from app.modules.audit.router import record_audit_log
from app.modules.auth.dependencies import AuthContext, get_auth_context, require_org_role
from app.modules.projects.router import get_authorized_project
from app.modules.pull_requests.models import Approval, PullRequest
from app.modules.repositories.models import RepositorySnapshot
from app.modules.requirements.models import (
    ChangeRequest,
    ExecutionJob,
    TransformationCycle,
    TransformationPlan,
    WorkflowEvent,
)
from app.modules.sandbox.runner import SandboxExecutionError, SandboxRunner
from app.modules.transformation.models import ExecutionArtifact, FileChange, SecurityEvent
from app.modules.transformation.schemas import (
    ExecuteTransformationRequest,
    ExecutionArtifactRead,
    FileChangeRead,
    SecurityEventRead,
    TransformationExecutionResponse,
)

router = APIRouter(prefix="/transformations", tags=["transformations"])
security_router = APIRouter(prefix="/security", tags=["security"])

_sandbox_runner: SandboxRunner | None = None
_artifact_storage: ArtifactStorageService | None = None


def get_sandbox_runner() -> SandboxRunner:
    global _sandbox_runner
    if _sandbox_runner is None:
        _sandbox_runner = SandboxRunner()
    return _sandbox_runner


def get_artifact_storage() -> ArtifactStorageService:
    global _artifact_storage
    if _artifact_storage is None:
        _artifact_storage = ArtifactStorageService()
    return _artifact_storage


@router.post("/{change_request_id}/execute", response_model=TransformationExecutionResponse)
def execute_transformation_cycle(
    change_request_id: uuid.UUID,
    payload: ExecuteTransformationRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    runner: SandboxRunner = Depends(get_sandbox_runner),
    storage: ArtifactStorageService = Depends(get_artifact_storage),
) -> TransformationExecutionResponse:
    """
    Execute Agent 5 (CodeTransformationAgent) inside an isolated sandbox workspace,
    then validate the resulting Git patch & tree through the Frontend-Only Policy Gate.
    """
    cr = db.scalar(
        select(ChangeRequest).where(
            ChangeRequest.id == change_request_id,
            ChangeRequest.organization_id == ctx.organization_id,
        )
    )
    if not cr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change request not found")

    project, _ = get_authorized_project(db, ctx, cr.project_id, Role.DEVELOPER)

    if cr.status in {"Cancelled", "Merged", "Approved"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Cannot execute in status '{cr.status}'")

    if not cr.snapshot_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Change request has no snapshot_id")

    snapshot = db.get(RepositorySnapshot, cr.snapshot_id)
    if not snapshot or not snapshot.workspace_path or not Path(snapshot.workspace_path).is_dir():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Snapshot workspace is unavailable on disk")

    latest_plan = db.scalar(
        select(TransformationPlan)
        .where(TransformationPlan.change_request_id == cr.id)
        .order_by(TransformationPlan.cycle_number.desc())
        .limit(1)
    )
    if not latest_plan or not latest_plan.policy_validated:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot execute transformation without a policy-validated plan",
        )

    existing_cycles = list(
        db.scalars(
            select(TransformationCycle)
            .where(TransformationCycle.change_request_id == cr.id)
            .order_by(TransformationCycle.cycle_number.asc())
        ).all()
    )
    # Reuse cycle 1 if it only ran planning (no CodeTransformationAgent job yet)
    target_cycle: TransformationCycle | None = None
    if len(existing_cycles) == 1:
        has_transform_job = db.scalar(
            select(ExecutionJob).where(
                ExecutionJob.cycle_id == existing_cycles[0].id,
                ExecutionJob.agent_name == AgentId.CODE_TRANSFORMATION.value,
            )
        )
        if not has_transform_job:
            target_cycle = existing_cycles[0]

    if target_cycle is None:
        next_num = len(existing_cycles) + 1
        if next_num > cr.max_cycles:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Maximum bounded transformation cycles ({cr.max_cycles}) reached; developer intervention required"
                ),
            )
        target_cycle = TransformationCycle(
            change_request_id=cr.id,
            cycle_number=next_num,
            status="transforming",
            repair_attempts=0,
            summary=payload.cycle_feedback or f"Cycle {next_num}: Automated transformation refinement.",
        )
        db.add(target_cycle)
        db.flush()

    target_cycle.status = "transforming"
    cr.status = "Transforming"
    started_at = datetime.now(UTC)

    plan_steps = (latest_plan.plan_json or {}).get("steps", [])
    req_changes = (cr.structured_spec or {}).get("required_changes", [])
    if payload.cycle_feedback:
        req_changes = [*req_changes, payload.cycle_feedback]

    operations = [
        {
            "action": step["action"],
            "targetFilePath": step["target_file_path"],
            "targetComponent": step["target_component"],
            "requiredChanges": req_changes,
        }
        for step in plan_steps
        if step.get("action") in {"modify_component", "create_component", "run_codemod"}
    ]
    if not operations:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Plan contains no executable component steps"
        )

    try:
        sb_result = runner.execute_transformation(
            source_snapshot_dir=Path(snapshot.workspace_path),
            cycle_id=target_cycle.id,
            change_request_id=cr.id,
            operations=operations,
            policy=project.policy,
        )
    except SandboxExecutionError as exc:
        cr.status = "Failed"
        target_cycle.status = "failed"
        db.add(
            ExecutionJob(
                cycle_id=target_cycle.id,
                agent_name=AgentId.CODE_TRANSFORMATION.value,
                status="failed",
                error_message=str(exc),
                started_at=started_at,
                finished_at=datetime.now(UTC),
            )
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

    # Store sandbox execution log artifact
    log_blob = storage.put_bytes(
        organization_id=ctx.organization_id,
        project_id=project.id,
        change_request_id=cr.id,
        filename=f"cycle_{target_cycle.cycle_number}_sandbox.log",
        data=sb_result.logs.encode("utf-8"),
    )
    log_artifact = ExecutionArtifact(
        organization_id=ctx.organization_id,
        project_id=project.id,
        change_request_id=cr.id,
        cycle_id=target_cycle.id,
        artifact_type="sandbox_log",
        object_key=log_blob.object_key,
        content_type=log_blob.content_type,
        byte_size=log_blob.byte_size,
        sha256=log_blob.sha256,
    )
    db.add(log_artifact)

    recorded_events: list[SecurityEvent] = []
    recorded_changes: list[FileChange] = []
    recorded_artifacts: list[ExecutionArtifact] = [log_artifact]

    if not sb_result.policy_check.passed:
        for v in sb_result.policy_check.violations:
            sec_ev = SecurityEvent(
                organization_id=ctx.organization_id,
                project_id=project.id,
                change_request_id=cr.id,
                severity=v.severity,
                event_type=v.event_type,
                violated_path=v.violated_path,
                details_json={"reason": v.reason, "cycle_number": target_cycle.cycle_number},
            )
            db.add(sec_ev)
            recorded_events.append(sec_ev)
            get_observability().record_security_violation(v.event_type)

        cr.status = "Failed"
        target_cycle.status = "security_rejected"
        db.add(
            ExecutionJob(
                cycle_id=target_cycle.id,
                agent_name=AgentId.CODE_TRANSFORMATION.value,
                status="blocked",
                output_summary={"isolation_mode": sb_result.isolation_mode, "violations": len(recorded_events)},
                error_message="Frontend-only policy gate rejected transformation output.",
                started_at=started_at,
                finished_at=datetime.now(UTC),
            )
        )
        db.add(
            WorkflowEvent(
                change_request_id=cr.id,
                event_type="security.policy_violation",
                payload_json={"cycle_number": target_cycle.cycle_number, "violations": len(recorded_events)},
                created_at=datetime.now(UTC),
            )
        )
        record_audit_log(
            db,
            organization_id=ctx.organization_id,
            project_id=project.id,
            actor_user_id=ctx.user.id,
            action="transformation.security_blocked",
            resource_type="change_request",
            resource_id=str(cr.id),
            metadata={"violations": [v.violated_path for v in sb_result.policy_check.violations]},
        )
        db.commit()
        return TransformationExecutionResponse(
            change_request_id=cr.id,
            cycle_id=target_cycle.id,
            cycle_number=target_cycle.cycle_number,
            status=cr.status,
            isolation_mode=sb_result.isolation_mode,
            branch_name=sb_result.branch_name,
            commit_sha=None,
            policy_passed=False,
            file_changes=[],
            security_events=[SecurityEventRead.model_validate(e) for e in recorded_events],
            artifacts=[ExecutionArtifactRead.model_validate(a) for a in recorded_artifacts],
        )

    # Store full diff artifact & per-file patches
    diff_blob = storage.put_bytes(
        organization_id=ctx.organization_id,
        project_id=project.id,
        change_request_id=cr.id,
        filename=f"cycle_{target_cycle.cycle_number}.patch",
        data=sb_result.full_diff.encode("utf-8"),
        content_type="text/x-diff; charset=utf-8",
    )
    diff_artifact = ExecutionArtifact(
        organization_id=ctx.organization_id,
        project_id=project.id,
        change_request_id=cr.id,
        cycle_id=target_cycle.id,
        artifact_type="git_diff",
        object_key=diff_blob.object_key,
        content_type=diff_blob.content_type,
        byte_size=diff_blob.byte_size,
        sha256=diff_blob.sha256,
    )
    db.add(diff_artifact)
    recorded_artifacts.append(diff_artifact)

    for fp in sb_result.file_patches:
        per_file_blob = storage.put_bytes(
            organization_id=ctx.organization_id,
            project_id=project.id,
            change_request_id=cr.id,
            filename=f"{Path(fp.file_path).name}.diff",
            data=fp.unified_diff.encode("utf-8"),
            content_type="text/x-diff; charset=utf-8",
        )
        fc = FileChange(
            cycle_id=target_cycle.id,
            change_request_id=cr.id,
            file_path=fp.file_path,
            change_type=fp.change_type,
            additions=fp.additions,
            deletions=fp.deletions,
            diff_object_key=per_file_blob.object_key,
            original_content=fp.original_content,
            modified_content=fp.modified_content,
            policy_status="allowed",
        )
        db.add(fc)
        recorded_changes.append(fc)

    cr.status = "Testing"
    target_cycle.status = "transformed"

    if sb_result.commit_sha:
        open_prs = db.scalars(
            select(PullRequest).where(
                PullRequest.change_request_id == cr.id,
                PullRequest.status == "open",
            )
        ).all()
        for open_pr in open_prs:
            open_pr.head_commit_sha = sb_result.commit_sha

        stale_approvals = db.scalars(
            select(Approval).where(
                Approval.change_request_id == cr.id,
                Approval.is_valid.is_(True),
                Approval.reviewed_commit_sha != sb_result.commit_sha,
            )
        ).all()
        for stale in stale_approvals:
            stale.is_valid = False

    db.add(
        ExecutionJob(
            cycle_id=target_cycle.id,
            agent_name=AgentId.CODE_TRANSFORMATION.value,
            status="completed",
            output_summary={
                "isolation_mode": sb_result.isolation_mode,
                "sandbox_repo_path": str(sb_result.sandbox_repo_path),
                "branch_name": sb_result.branch_name,
                "commit_sha": sb_result.commit_sha,
                "files_changed": len(recorded_changes),
            },
            started_at=started_at,
            finished_at=datetime.now(UTC),
        )
    )
    db.add(
        WorkflowEvent(
            change_request_id=cr.id,
            event_type="transformation.executed",
            payload_json={
                "cycle_number": target_cycle.cycle_number,
                "files_changed": len(recorded_changes),
                "commit_sha": sb_result.commit_sha,
            },
            created_at=datetime.now(UTC),
        )
    )
    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=project.id,
        actor_user_id=ctx.user.id,
        action="transformation.execute",
        resource_type="change_request",
        resource_id=str(cr.id),
        metadata={"cycle_number": target_cycle.cycle_number, "files_changed": len(recorded_changes)},
    )
    db.commit()
    for item in [*recorded_changes, *recorded_artifacts]:
        db.refresh(item)

    return TransformationExecutionResponse(
        change_request_id=cr.id,
        cycle_id=target_cycle.id,
        cycle_number=target_cycle.cycle_number,
        status=cr.status,
        isolation_mode=sb_result.isolation_mode,
        branch_name=sb_result.branch_name,
        commit_sha=sb_result.commit_sha,
        policy_passed=True,
        file_changes=[FileChangeRead.model_validate(c) for c in recorded_changes],
        security_events=[],
        artifacts=[ExecutionArtifactRead.model_validate(a) for a in recorded_artifacts],
    )


@router.get("/{change_request_id}/changes", response_model=list[FileChangeRead])
def list_transformation_file_changes(
    change_request_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[FileChangeRead]:
    cr = db.scalar(
        select(ChangeRequest).where(
            ChangeRequest.id == change_request_id,
            ChangeRequest.organization_id == ctx.organization_id,
        )
    )
    if not cr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change request not found")
    get_authorized_project(db, ctx, cr.project_id, Role.VIEWER)

    rows = db.scalars(
        select(FileChange)
        .where(FileChange.change_request_id == cr.id)
        .order_by(FileChange.created_at.desc(), FileChange.file_path.asc())
    ).all()
    return [FileChangeRead.model_validate(r) for r in rows]


@security_router.get("/events", response_model=PaginatedResponse[SecurityEventRead])
def list_security_events(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_org_role(Role.REVIEWER)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[SecurityEventRead]:
    """List frontend-only policy violation security events scoped to the active organization."""
    filters = [SecurityEvent.organization_id == ctx.organization_id]
    total = db.scalar(select(func.count()).select_from(SecurityEvent).where(*filters)) or 0
    rows = db.scalars(
        select(SecurityEvent).where(*filters).order_by(SecurityEvent.created_at.desc()).offset(offset).limit(limit)
    ).all()
    return PaginatedResponse(
        items=[SecurityEventRead.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )
