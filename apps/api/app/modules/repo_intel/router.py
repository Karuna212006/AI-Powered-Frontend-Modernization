import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.schemas import PaginatedResponse
from app.core.security import Role
from app.modules.audit.router import record_audit_log
from app.modules.auth.dependencies import AuthContext, get_auth_context
from app.modules.projects.router import _resolve_project_role, get_authorized_project
from app.modules.repo_intel.adapter import FrameworkAdapterRegistry, RepoAnalysisError
from app.modules.repo_intel.models import Component, ComponentDependency, DesignToken
from app.modules.repo_intel.schemas import (
    ComponentDetailRead,
    ComponentGraphResponse,
    ComponentSummaryRead,
    DesignTokenRead,
    GraphEdgeRead,
    GraphNodeRead,
    RelatedComponentRef,
    SnapshotAnalysisResponse,
)
from app.modules.repositories.models import Repository, RepositorySnapshot

router = APIRouter(prefix="/components", tags=["components"])

_adapter_registry: FrameworkAdapterRegistry | None = None


def get_adapter_registry() -> FrameworkAdapterRegistry:
    global _adapter_registry
    if _adapter_registry is None:
        _adapter_registry = FrameworkAdapterRegistry()
    return _adapter_registry


def _get_authorized_snapshot(
    db: Session,
    ctx: AuthContext,
    snapshot_id: uuid.UUID,
    min_role: Role = Role.VIEWER,
) -> RepositorySnapshot:
    snapshot = db.scalar(
        select(RepositorySnapshot).where(
            RepositorySnapshot.id == snapshot_id,
            RepositorySnapshot.organization_id == ctx.organization_id,
        )
    )
    if not snapshot:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Snapshot not found")
    get_authorized_project(db, ctx, snapshot.project_id, min_role)
    return snapshot


@router.post("/snapshots/{snapshot_id}/analyze", response_model=SnapshotAnalysisResponse)
def analyze_snapshot_components(
    snapshot_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    registry: FrameworkAdapterRegistry = Depends(get_adapter_registry),
) -> SnapshotAnalysisResponse:
    """Run AST repository intelligence on an isolated cloned snapshot workspace."""
    snapshot = _get_authorized_snapshot(db, ctx, snapshot_id, Role.DEVELOPER)
    if not snapshot.workspace_path or not Path(snapshot.workspace_path).is_dir():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Snapshot workspace directory is missing on disk; clone a fresh snapshot first",
        )

    workspace_dir = Path(snapshot.workspace_path)
    adapter = registry.select_adapter(workspace_dir)
    try:
        report = adapter.analyze(workspace_dir)
    except RepoAnalysisError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

    # Clear any prior analysis for this snapshot (idempotent re-analysis)
    db.execute(delete(ComponentDependency).where(ComponentDependency.snapshot_id == snapshot.id))
    db.execute(delete(DesignToken).where(DesignToken.snapshot_id == snapshot.id))
    db.execute(delete(Component).where(Component.snapshot_id == snapshot.id))
    db.flush()

    comp_lookup: dict[tuple[str, str], Component] = {}
    for item in report.components:
        comp = Component(
            organization_id=ctx.organization_id,
            project_id=snapshot.project_id,
            snapshot_id=snapshot.id,
            name=item.name,
            file_path=item.filePath,
            framework=item.framework,
            export_type=item.exportType,
            category=item.category,
            props_type_name=item.propsTypeName,
            props_schema=[p.model_dump() for p in item.props],
            hooks=item.hooks,
            imports=item.imports,
            styles=item.styles,
            test_files=item.testFiles,
            last_commit_sha=snapshot.commit_sha,
        )
        db.add(comp)
        comp_lookup[(item.filePath, item.name)] = comp
    db.flush()

    deps_created = 0
    for edge in report.dependencies:
        src = comp_lookup.get((edge.sourceFilePath, edge.sourceName))
        tgt = comp_lookup.get((edge.targetFilePath, edge.targetName))
        if not src or not tgt:
            continue
        db.add(
            ComponentDependency(
                snapshot_id=snapshot.id,
                source_component_id=src.id,
                target_component_id=tgt.id,
                dependency_type=edge.dependencyType,
            )
        )
        deps_created += 1

    for tok in report.designTokens:
        db.add(
            DesignToken(
                snapshot_id=snapshot.id,
                token_name=tok.tokenName,
                category=tok.category,
                value=tok.value,
                source_path=tok.sourcePath,
            )
        )

    framework_meta = report.framework.model_dump()
    repo = db.get(Repository, snapshot.repository_id)
    if repo:
        repo.framework_metadata = framework_meta
    snapshot.indexed_at = datetime.now(UTC)

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=snapshot.project_id,
        actor_user_id=ctx.user.id,
        action="repository.snapshot.analyze",
        resource_type="repository_snapshot",
        resource_id=str(snapshot.id),
        metadata={
            "adapter": adapter.name,
            "components_count": len(comp_lookup),
            "dependencies_count": deps_created,
            "tokens_count": len(report.designTokens),
        },
    )
    db.commit()

    return SnapshotAnalysisResponse(
        snapshot_id=snapshot.id,
        commit_sha=snapshot.commit_sha,
        framework_metadata=framework_meta,
        components_count=len(comp_lookup),
        dependencies_count=deps_created,
        tokens_count=len(report.designTokens),
    )


@router.get("", response_model=PaginatedResponse[ComponentSummaryRead])
def list_components(
    snapshot_id: uuid.UUID | None = Query(default=None),
    project_id: uuid.UUID | None = Query(default=None),
    category: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ComponentSummaryRead]:
    """List AST-discovered components scoped to authorized projects in the active organization."""
    filters = [Component.organization_id == ctx.organization_id]
    if snapshot_id:
        _get_authorized_snapshot(db, ctx, snapshot_id, Role.VIEWER)
        filters.append(Component.snapshot_id == snapshot_id)
    if project_id:
        get_authorized_project(db, ctx, project_id, Role.VIEWER)
        filters.append(Component.project_id == project_id)
    if category and category != "all":
        filters.append(Component.category == category)
    if search:
        filters.append(Component.name.ilike(f"%{search}%"))

    rows = db.scalars(select(Component).where(*filters).order_by(Component.file_path.asc(), Component.name.asc())).all()
    authorized = [r for r in rows if _resolve_project_role(db, ctx, r.project_id) is not None]
    total = len(authorized)
    page = authorized[offset : offset + limit]
    return PaginatedResponse(
        items=[ComponentSummaryRead.model_validate(item) for item in page],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/snapshots/{snapshot_id}/graph", response_model=ComponentGraphResponse)
def get_snapshot_component_graph(
    snapshot_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ComponentGraphResponse:
    """Return component nodes and directed dependency edges for React Flow visualization."""
    snapshot = _get_authorized_snapshot(db, ctx, snapshot_id, Role.VIEWER)
    comps = db.scalars(select(Component).where(Component.snapshot_id == snapshot.id)).all()
    edges = db.scalars(select(ComponentDependency).where(ComponentDependency.snapshot_id == snapshot.id)).all()

    consumer_counts: dict[uuid.UUID, int] = {}
    for edge in edges:
        consumer_counts[edge.target_component_id] = consumer_counts.get(edge.target_component_id, 0) + 1

    return ComponentGraphResponse(
        snapshot_id=snapshot.id,
        nodes=[
            GraphNodeRead(
                id=str(c.id),
                name=c.name,
                file_path=c.file_path,
                category=c.category,
                export_type=c.export_type,
                consumer_count=consumer_counts.get(c.id, 0),
            )
            for c in comps
        ],
        edges=[
            GraphEdgeRead(
                id=str(e.id),
                source=str(e.source_component_id),
                target=str(e.target_component_id),
                dependency_type=e.dependency_type,
            )
            for e in edges
        ],
    )


@router.get("/snapshots/{snapshot_id}/tokens", response_model=list[DesignTokenRead])
def list_snapshot_tokens(
    snapshot_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[DesignTokenRead]:
    """List design tokens extracted from CSS/theme files in the snapshot."""
    snapshot = _get_authorized_snapshot(db, ctx, snapshot_id, Role.VIEWER)
    rows = db.scalars(
        select(DesignToken)
        .where(DesignToken.snapshot_id == snapshot.id)
        .order_by(DesignToken.category.asc(), DesignToken.token_name.asc())
    ).all()
    return [DesignTokenRead.model_validate(r) for r in rows]


@router.get("/{component_id}", response_model=ComponentDetailRead)
def get_component_detail(
    component_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ComponentDetailRead:
    """Return full component metadata including props, hooks, child dependencies, and parent usages."""
    comp = db.scalar(
        select(Component).where(
            Component.id == component_id,
            Component.organization_id == ctx.organization_id,
        )
    )
    if not comp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Component not found")
    get_authorized_project(db, ctx, comp.project_id, Role.VIEWER)

    outgoing = db.execute(
        select(ComponentDependency, Component)
        .join(Component, Component.id == ComponentDependency.target_component_id)
        .where(ComponentDependency.source_component_id == comp.id)
    ).all()

    incoming = db.execute(
        select(ComponentDependency, Component)
        .join(Component, Component.id == ComponentDependency.source_component_id)
        .where(ComponentDependency.target_component_id == comp.id)
    ).all()

    usage_count = (
        db.scalar(
            select(func.count())
            .select_from(ComponentDependency)
            .where(ComponentDependency.target_component_id == comp.id)
        )
        or 0
    )

    summary = ComponentSummaryRead.model_validate(comp)
    return ComponentDetailRead(
        **summary.model_dump(),
        dependencies=[
            RelatedComponentRef(
                id=target.id,
                name=target.name,
                file_path=target.file_path,
                dependency_type=edge.dependency_type,
            )
            for edge, target in outgoing
        ],
        usages=[
            RelatedComponentRef(
                id=source.id,
                name=source.name,
                file_path=source.file_path,
                dependency_type=edge.dependency_type,
            )
            for edge, source in incoming
        ],
        is_shared=usage_count > 1,
    )
