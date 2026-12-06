import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import Role
from app.modules.agents.llm_gateway import LLMGateway
from app.modules.agents.specialists import AgentId, build_transformation_plan
from app.modules.audit.router import record_audit_log
from app.modules.auth.dependencies import AuthContext, get_auth_context
from app.modules.figma.models import FigmaDesignReference
from app.modules.projects.router import _resolve_project_role, get_authorized_project
from app.modules.repo_intel.models import Component
from app.modules.repositories.models import RepositorySnapshot
from app.modules.requirements.impact_analyzer import analyze_impact
from app.modules.requirements.models import (
    ChangeRequest,
    ExecutionJob,
    TransformationCycle,
    TransformationPlan,
    WorkflowEvent,
)
from app.modules.requirements.requirement_engine import process_requirement
from app.modules.requirements.schemas import (
    ChangeRequestCreate,
    ChangeRequestDetailRead,
    ChangeRequestRead,
    ExecutionJobRead,
    TransformationCycleRead,
    TransformationPlanRead,
    WorkflowEventRead,
)

router = APIRouter(prefix="/requirements", tags=["requirements"])


def _emit_event(db: Session, change_request_id: uuid.UUID, event_type: str, payload: dict) -> None:
    db.add(
        WorkflowEvent(
            change_request_id=change_request_id,
            event_type=event_type,
            payload_json=payload,
            created_at=datetime.now(UTC),
        )
    )


@router.post("", response_model=ChangeRequestDetailRead, status_code=status.HTTP_201_CREATED)
def create_and_plan_change_request(
    payload: ChangeRequestCreate,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ChangeRequestDetailRead:
    """
    Create a transformation change request and execute Phase 4-5 analysis & planning pipeline:
    Repo Context -> Requirement Understanding -> Impact Analysis -> Policy-Validated Plan.
    """
    project, _ = get_authorized_project(db, ctx, payload.project_id, Role.DEVELOPER)

    snapshot: RepositorySnapshot | None = None
    if payload.snapshot_id:
        snapshot = db.scalar(
            select(RepositorySnapshot).where(
                RepositorySnapshot.id == payload.snapshot_id,
                RepositorySnapshot.project_id == project.id,
                RepositorySnapshot.organization_id == ctx.organization_id,
            )
        )
        if not snapshot:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Snapshot not found for this project")

    figma_ref: FigmaDesignReference | None = None
    if payload.figma_reference_id:
        figma_ref = db.scalar(
            select(FigmaDesignReference).where(
                FigmaDesignReference.id == payload.figma_reference_id,
                FigmaDesignReference.project_id == project.id,
                FigmaDesignReference.organization_id == ctx.organization_id,
            )
        )
        if not figma_ref:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Figma reference not found for project")

    available_components: list[str] = []
    if snapshot:
        available_components = list(
            db.scalars(select(Component.name).where(Component.snapshot_id == snapshot.id)).all()
        )

    now = datetime.now(UTC)
    cr_id = uuid.uuid4()
    workflow_id = f"eftp-cr-{cr_id}"

    cr = ChangeRequest(
        id=cr_id,
        organization_id=ctx.organization_id,
        project_id=project.id,
        snapshot_id=snapshot.id if snapshot else None,
        figma_reference_id=figma_ref.id if figma_ref else None,
        created_by_user_id=ctx.user.id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        target_component_names=payload.target_component_names,
        acceptance_criteria=payload.acceptance_criteria,
        constraints=payload.constraints,
        base_commit_sha=snapshot.commit_sha if snapshot else None,
        status="Analyzing",
        temporal_workflow_id=workflow_id,
        max_cycles=payload.max_cycles,
    )
    db.add(cr)
    db.flush()
    _emit_event(
        db,
        cr.id,
        "workflow.submitted",
        {
            "temporal_host_configured": bool(get_settings().temporal_host),
            "orchestration_mode": "temporal" if get_settings().temporal_host else "local_control_plane",
        },
    )

    cycle = TransformationCycle(
        change_request_id=cr.id,
        cycle_number=1,
        status="analyzing",
        repair_attempts=0,
        summary="Cycle 1: Requirement understanding, impact analysis, and policy-validated planning.",
    )
    db.add(cycle)
    db.flush()

    # Agent 1: Repository Analysis context
    db.add(
        ExecutionJob(
            cycle_id=cycle.id,
            agent_name=AgentId.REPO_ANALYSIS.value,
            status="completed",
            output_summary={
                "snapshot_id": str(snapshot.id) if snapshot else None,
                "indexed_components": len(available_components),
            },
            started_at=now,
            finished_at=datetime.now(UTC),
        )
    )

    # Agent 2: Requirement Understanding (with optional LiteLLM enrichment if configured)
    spec = process_requirement(
        title=payload.title,
        description=payload.description,
        target_component_names=payload.target_component_names,
        acceptance_criteria=payload.acceptance_criteria,
        constraints=payload.constraints,
        available_component_names=available_components,
        figma_spec=figma_ref.extracted_spec if figma_ref else None,
    )
    llm = LLMGateway()
    if llm.is_configured():
        llm_res = llm.chat_json(
            db=db,
            organization_id=ctx.organization_id,
            project_id=project.id,
            change_request_id=cr.id,
            system_prompt="Extract objective, risk_level, and target_components as JSON.",
            user_prompt=f"Title: {payload.title}\nDescription: {payload.description}",
        )
        if llm_res:
            spec.analysis_source = "litellm"

    cr.structured_spec = spec.model_dump()
    cr.ambiguities = spec.ambiguities
    cr.clarification_needed = spec.clarification_needed
    db.add(
        ExecutionJob(
            cycle_id=cycle.id,
            agent_name=AgentId.REQUIREMENT_UNDERSTANDING.value,
            status="completed",
            output_summary={"risk_level": spec.risk_level, "clarification_needed": spec.clarification_needed},
            started_at=now,
            finished_at=datetime.now(UTC),
        )
    )

    # Agent 3: Impact Analysis
    impact = analyze_impact(
        db,
        snapshot_id=snapshot.id if snapshot else None,
        target_component_names=spec.target_components,
    )
    cr.impact_analysis = impact.model_dump()
    db.add(
        ExecutionJob(
            cycle_id=cycle.id,
            agent_name=AgentId.IMPACT_ANALYSIS.value,
            status="completed",
            output_summary={
                "blast_radius_count": impact.blast_radius_count,
                "regression_risk": impact.regression_risk,
            },
            started_at=now,
            finished_at=datetime.now(UTC),
        )
    )

    # Agent 4: Transformation Planning + Frontend-Only Policy Validation
    plan_spec = build_transformation_plan(spec=spec, impact=impact, policy=project.policy)
    plan_row = TransformationPlan(
        organization_id=ctx.organization_id,
        change_request_id=cr.id,
        cycle_number=1,
        plan_json=plan_spec.model_dump(),
        policy_validated=plan_spec.policy_validated,
        policy_violations=plan_spec.policy_violations,
    )
    db.add(plan_row)
    db.add(
        ExecutionJob(
            cycle_id=cycle.id,
            agent_name=AgentId.TRANSFORMATION_PLANNING.value,
            status="completed" if plan_spec.policy_validated else "blocked",
            output_summary={
                "steps_count": len(plan_spec.steps),
                "policy_validated": plan_spec.policy_validated,
            },
            started_at=now,
            finished_at=datetime.now(UTC),
        )
    )

    if spec.out_of_scope_flags:
        cr.status = "Failed"
        cycle.status = "rejected_out_of_scope"
    elif spec.clarification_needed:
        cr.status = "Clarification Needed"
        cycle.status = "awaiting_clarification"
    else:
        cr.status = "Planning"
        cycle.status = "planned"

    _emit_event(
        db,
        cr.id,
        "workflow.plan_generated",
        {
            "status": cr.status,
            "policy_validated": plan_spec.policy_validated,
            "steps_count": len(plan_spec.steps),
        },
    )
    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=project.id,
        actor_user_id=ctx.user.id,
        action="change_request.plan",
        resource_type="change_request",
        resource_id=str(cr.id),
        metadata={"status": cr.status, "policy_validated": plan_spec.policy_validated},
    )
    db.commit()
    return get_change_request_detail(cr.id, ctx=ctx, db=db)


@router.get("", response_model=list[ChangeRequestRead])
def list_change_requests(
    project_id: uuid.UUID | None = Query(default=None),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[ChangeRequestRead]:
    stmt = select(ChangeRequest).where(ChangeRequest.organization_id == ctx.organization_id)
    if project_id:
        get_authorized_project(db, ctx, project_id, Role.VIEWER)
        stmt = stmt.where(ChangeRequest.project_id == project_id)
    rows = db.scalars(stmt.order_by(ChangeRequest.created_at.desc())).all()
    authorized = [r for r in rows if _resolve_project_role(db, ctx, r.project_id) is not None]
    return [ChangeRequestRead.model_validate(r) for r in authorized]


@router.get("/{request_id}", response_model=ChangeRequestDetailRead)
def get_change_request_detail(
    request_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ChangeRequestDetailRead:
    cr = db.scalar(
        select(ChangeRequest).where(
            ChangeRequest.id == request_id,
            ChangeRequest.organization_id == ctx.organization_id,
        )
    )
    if not cr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change request not found")
    get_authorized_project(db, ctx, cr.project_id, Role.VIEWER)

    plans = list(
        db.scalars(
            select(TransformationPlan)
            .where(TransformationPlan.change_request_id == cr.id)
            .order_by(TransformationPlan.cycle_number.asc())
        ).all()
    )
    cycles = list(
        db.scalars(
            select(TransformationCycle)
            .where(TransformationCycle.change_request_id == cr.id)
            .order_by(TransformationCycle.cycle_number.asc())
        ).all()
    )
    cycle_ids = [c.id for c in cycles]
    jobs = (
        list(
            db.scalars(
                select(ExecutionJob).where(ExecutionJob.cycle_id.in_(cycle_ids)).order_by(ExecutionJob.created_at.asc())
            ).all()
        )
        if cycle_ids
        else []
    )
    events = list(
        db.scalars(
            select(WorkflowEvent)
            .where(WorkflowEvent.change_request_id == cr.id)
            .order_by(WorkflowEvent.created_at.asc())
        ).all()
    )

    base = ChangeRequestRead.model_validate(cr)
    return ChangeRequestDetailRead(
        **base.model_dump(),
        plans=[TransformationPlanRead.model_validate(p) for p in plans],
        cycles=[TransformationCycleRead.model_validate(c) for c in cycles],
        jobs=[ExecutionJobRead.model_validate(j) for j in jobs],
        events=[WorkflowEventRead.model_validate(e) for e in events],
    )


@router.post("/{request_id}/cancel", response_model=ChangeRequestRead)
def cancel_change_request(
    request_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ChangeRequestRead:
    cr = db.scalar(
        select(ChangeRequest).where(
            ChangeRequest.id == request_id,
            ChangeRequest.organization_id == ctx.organization_id,
        )
    )
    if not cr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change request not found")
    get_authorized_project(db, ctx, cr.project_id, Role.DEVELOPER)

    cr.status = "Cancelled"
    _emit_event(db, cr.id, "workflow.cancelled", {"cancelled_by": str(ctx.user.id)})
    db.commit()
    db.refresh(cr)
    return ChangeRequestRead.model_validate(cr)
