import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import Role
from app.core.storage import ArtifactStorageService
from app.modules.agents.specialists import AgentId
from app.modules.audit.router import record_audit_log
from app.modules.auth.dependencies import AuthContext, get_auth_context
from app.modules.projects.router import get_authorized_project
from app.modules.requirements.models import ChangeRequest, ExecutionJob, TransformationCycle, WorkflowEvent
from app.modules.testing.models import TestArtifact, TestRun
from app.modules.testing.runner import TestingEngine
from app.modules.testing.schemas import TestExecutionSummaryResponse, TestRunRead
from app.modules.transformation.models import FileChange
from app.modules.transformation.router import get_artifact_storage

router = APIRouter(prefix="/tests", tags=["tests"])

_testing_engine: TestingEngine | None = None


def get_testing_engine() -> TestingEngine:
    global _testing_engine
    if _testing_engine is None:
        _testing_engine = TestingEngine()
    return _testing_engine


@router.post("/{change_request_id}/run", response_model=TestExecutionSummaryResponse)
def run_validation_tests(
    change_request_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    engine: TestingEngine = Depends(get_testing_engine),
    storage: ArtifactStorageService = Depends(get_artifact_storage),
) -> TestExecutionSummaryResponse:
    """Execute Agent 6 (TestingAgent) validation suites on the latest transformed sandbox."""
    cr = db.scalar(
        select(ChangeRequest).where(
            ChangeRequest.id == change_request_id,
            ChangeRequest.organization_id == ctx.organization_id,
        )
    )
    if not cr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change request not found")
    project, _ = get_authorized_project(db, ctx, cr.project_id, Role.DEVELOPER)

    latest_cycle = db.scalar(
        select(TransformationCycle)
        .where(TransformationCycle.change_request_id == cr.id)
        .order_by(TransformationCycle.cycle_number.desc())
        .limit(1)
    )
    if not latest_cycle:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No transformation cycle found")

    transform_job = db.scalar(
        select(ExecutionJob)
        .where(
            ExecutionJob.cycle_id == latest_cycle.id,
            ExecutionJob.agent_name == AgentId.CODE_TRANSFORMATION.value,
            ExecutionJob.status == "completed",
        )
        .order_by(ExecutionJob.created_at.desc())
        .limit(1)
    )
    if not transform_job:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Execute a sandbox transformation cycle before running validation tests",
        )

    sandbox_path_str = (transform_job.output_summary or {}).get("sandbox_repo_path")
    if not sandbox_path_str or not Path(sandbox_path_str).is_dir():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sandbox directory unavailable on disk")

    modified_files = list(db.scalars(select(FileChange.file_path).where(FileChange.cycle_id == latest_cycle.id)).all())

    started_at = datetime.now(UTC)
    suite_results = engine.run_all(Path(sandbox_path_str), modified_files)

    saved_runs: list[TestRun] = []
    any_failed = False
    for res in suite_results:
        if res.status == "failed":
            any_failed = True
        run_row = TestRun(
            organization_id=ctx.organization_id,
            project_id=project.id,
            change_request_id=cr.id,
            cycle_id=latest_cycle.id,
            suite_type=res.suite_type,
            status=res.status,
            summary_json={**res.summary, "log_excerpt": res.log_output[:1000]},
            duration_ms=res.duration_ms,
        )
        db.add(run_row)
        db.flush()

        blob = storage.put_bytes(
            organization_id=ctx.organization_id,
            project_id=project.id,
            change_request_id=cr.id,
            filename=f"{res.suite_type}.log",
            data=res.log_output.encode("utf-8"),
        )
        db.add(
            TestArtifact(
                test_run_id=run_row.id,
                name=f"{res.suite_type}.log",
                object_key=blob.object_key,
                content_type=blob.content_type,
                byte_size=blob.byte_size,
            )
        )
        saved_runs.append(run_row)

    if any_failed:
        cr.status = "Repairing"
        latest_cycle.repair_attempts += 1
        latest_cycle.status = "tests_failed"
    else:
        cr.status = "Visual validation"
        latest_cycle.status = "tests_passed"

    db.add(
        ExecutionJob(
            cycle_id=latest_cycle.id,
            agent_name=AgentId.TESTING.value,
            status="failed" if any_failed else "completed",
            output_summary={
                "total_suites": len(saved_runs),
                "failed": sum(1 for r in saved_runs if r.status == "failed"),
                "passed": sum(1 for r in saved_runs if r.status == "passed"),
                "skipped": sum(1 for r in saved_runs if r.status == "skipped_not_configured"),
            },
            started_at=started_at,
            finished_at=datetime.now(UTC),
        )
    )
    db.add(
        WorkflowEvent(
            change_request_id=cr.id,
            event_type="testing.completed",
            payload_json={"all_passed": not any_failed, "status": cr.status},
            created_at=datetime.now(UTC),
        )
    )
    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=project.id,
        actor_user_id=ctx.user.id,
        action="testing.run",
        resource_type="change_request",
        resource_id=str(cr.id),
        metadata={"all_passed": not any_failed},
    )
    db.commit()

    refreshed = list(
        db.scalars(
            select(TestRun)
            .options(joinedload(TestRun.artifacts))
            .where(TestRun.id.in_([r.id for r in saved_runs]))
            .order_by(TestRun.created_at.asc())
        )
        .unique()
        .all()
    )
    return TestExecutionSummaryResponse(
        change_request_id=cr.id,
        cycle_id=latest_cycle.id,
        status=cr.status,
        all_passed=not any_failed,
        runs=[TestRunRead.model_validate(r) for r in refreshed],
    )


@router.get("/{change_request_id}", response_model=list[TestRunRead])
def list_test_runs(
    change_request_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[TestRunRead]:
    cr = db.scalar(
        select(ChangeRequest).where(
            ChangeRequest.id == change_request_id,
            ChangeRequest.organization_id == ctx.organization_id,
        )
    )
    if not cr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change request not found")
    get_authorized_project(db, ctx, cr.project_id, Role.VIEWER)

    rows = list(
        db.scalars(
            select(TestRun)
            .options(joinedload(TestRun.artifacts))
            .where(TestRun.change_request_id == cr.id)
            .order_by(TestRun.created_at.desc())
        )
        .unique()
        .all()
    )
    return [TestRunRead.model_validate(r) for r in rows]
