import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import Role
from app.core.storage import ArtifactStorageService
from app.modules.agents.specialists import AgentId
from app.modules.audit.router import record_audit_log
from app.modules.auth.dependencies import AuthContext, get_auth_context
from app.modules.projects.router import get_authorized_project
from app.modules.requirements.models import ChangeRequest, ExecutionJob, TransformationCycle, WorkflowEvent
from app.modules.transformation.models import ExecutionArtifact, FileChange
from app.modules.transformation.router import get_artifact_storage
from app.modules.visual.comparator import VisualComparator
from app.modules.visual.models import VisualComparison
from app.modules.visual.schemas import (
    RunVisualComparisonRequest,
    VisualComparisonRead,
    VisualComparisonSummaryResponse,
)

router = APIRouter(prefix="/comparisons", tags=["comparisons"])
artifacts_router = APIRouter(prefix="/artifacts", tags=["artifacts"])

_visual_comparator: VisualComparator | None = None


def get_visual_comparator() -> VisualComparator:
    global _visual_comparator
    if _visual_comparator is None:
        _visual_comparator = VisualComparator()
    return _visual_comparator


@router.post("/{change_request_id}/run", response_model=VisualComparisonSummaryResponse)
def run_visual_comparison(
    change_request_id: uuid.UUID,
    payload: RunVisualComparisonRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    comparator: VisualComparator = Depends(get_visual_comparator),
    storage: ArtifactStorageService = Depends(get_artifact_storage),
) -> VisualComparisonSummaryResponse:
    """Execute Agent 7 (VisualValidationAgent) across desktop, tablet, and mobile viewports."""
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

    changes = list(db.scalars(select(FileChange).where(FileChange.cycle_id == latest_cycle.id)).all())
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Execute a sandbox transformation cycle before running visual comparison",
        )

    started_at = datetime.now(UTC)
    vp_results = comparator.compare_snapshots(
        original_sources=[c.original_content for c in changes],
        modified_sources=[c.modified_content for c in changes],
        threshold=payload.threshold,
    )

    saved_rows: list[VisualComparison] = []
    all_passed = True

    for vp in vp_results:
        if not vp.passed:
            all_passed = False

        base_blob = storage.put_bytes(
            organization_id=ctx.organization_id,
            project_id=project.id,
            change_request_id=cr.id,
            filename=f"{vp.viewport}_baseline.png",
            data=vp.baseline_png,
            content_type="image/png",
        )
        mod_blob = storage.put_bytes(
            organization_id=ctx.organization_id,
            project_id=project.id,
            change_request_id=cr.id,
            filename=f"{vp.viewport}_modified.png",
            data=vp.modified_png,
            content_type="image/png",
        )
        diff_blob = storage.put_bytes(
            organization_id=ctx.organization_id,
            project_id=project.id,
            change_request_id=cr.id,
            filename=f"{vp.viewport}_diff.png",
            data=vp.diff_png,
            content_type="image/png",
        )

        for art_type, blob in (
            ("screenshot_baseline", base_blob),
            ("screenshot_modified", mod_blob),
            ("screenshot_diff", diff_blob),
        ):
            db.add(
                ExecutionArtifact(
                    organization_id=ctx.organization_id,
                    project_id=project.id,
                    change_request_id=cr.id,
                    cycle_id=latest_cycle.id,
                    artifact_type=art_type,
                    object_key=blob.object_key,
                    content_type=blob.content_type,
                    byte_size=blob.byte_size,
                    sha256=blob.sha256,
                )
            )

        vc = VisualComparison(
            organization_id=ctx.organization_id,
            project_id=project.id,
            change_request_id=cr.id,
            cycle_id=latest_cycle.id,
            viewport=vp.viewport,
            width=vp.width,
            height=vp.height,
            baseline_object_key=base_blob.object_key,
            modified_object_key=mod_blob.object_key,
            diff_object_key=diff_blob.object_key,
            pixel_diff_ratio=vp.pixel_diff_ratio,
            threshold=vp.threshold,
            layout_metrics=vp.layout_metrics,
            passed=vp.passed,
            notes=vp.notes,
        )
        db.add(vc)
        saved_rows.append(vc)

    cr.status = "Awaiting review" if all_passed else "Repairing"
    latest_cycle.status = "validated" if all_passed else "visual_regression_detected"

    db.add(
        ExecutionJob(
            cycle_id=latest_cycle.id,
            agent_name=AgentId.VISUAL_VALIDATION.value,
            status="completed" if all_passed else "failed",
            output_summary={"viewports": len(saved_rows), "all_passed": all_passed},
            started_at=started_at,
            finished_at=datetime.now(UTC),
        )
    )
    db.add(
        WorkflowEvent(
            change_request_id=cr.id,
            event_type="visual_validation.completed",
            payload_json={"all_passed": all_passed, "status": cr.status},
            created_at=datetime.now(UTC),
        )
    )
    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=project.id,
        actor_user_id=ctx.user.id,
        action="visual_validation.run",
        resource_type="change_request",
        resource_id=str(cr.id),
        metadata={"all_passed": all_passed},
    )
    db.commit()
    for row in saved_rows:
        db.refresh(row)

    return VisualComparisonSummaryResponse(
        change_request_id=cr.id,
        cycle_id=latest_cycle.id,
        status=cr.status,
        all_passed=all_passed,
        comparisons=[VisualComparisonRead.model_validate(r) for r in saved_rows],
    )


@router.get("/{change_request_id}", response_model=list[VisualComparisonRead])
def list_visual_comparisons(
    change_request_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[VisualComparisonRead]:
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
        select(VisualComparison)
        .where(VisualComparison.change_request_id == cr.id)
        .order_by(VisualComparison.created_at.desc())
    ).all()
    return [VisualComparisonRead.model_validate(r) for r in rows]


@artifacts_router.get("/content")
def get_artifact_content(
    key: str = Query(min_length=3),
    ctx: AuthContext = Depends(get_auth_context),
    storage: ArtifactStorageService = Depends(get_artifact_storage),
) -> Response:
    """Serve stored artifact bytes strictly scoped to the caller's active organization."""
    if not key.startswith(f"{ctx.organization_id}/"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant artifact access denied")
    try:
        data = storage.get_bytes(key)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found") from exc

    media_type = "image/png" if key.endswith(".png") else "text/plain; charset=utf-8"
    return Response(content=data, media_type=media_type)
