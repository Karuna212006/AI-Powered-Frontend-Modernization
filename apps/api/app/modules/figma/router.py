import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import Role
from app.modules.audit.router import record_audit_log
from app.modules.auth.dependencies import AuthContext, get_auth_context, require_org_role
from app.modules.figma.design_interpreter import interpret_figma_node
from app.modules.figma.figma_client import (
    FigmaClient,
    FigmaIntegrationError,
    decrypt_figma_token,
    encrypt_figma_token,
)
from app.modules.figma.models import FigmaConnection, FigmaDesignReference
from app.modules.figma.schemas import (
    FigmaConnectionCreate,
    FigmaConnectionRead,
    FigmaDesignReferenceRead,
    FigmaFileInspectResponse,
    FigmaNodeSummary,
    FigmaReferenceCreate,
)
from app.modules.projects.router import _resolve_project_role, get_authorized_project
from app.modules.repo_intel.models import Component

router = APIRouter(prefix="/figma", tags=["figma"])

_figma_client: FigmaClient | None = None


def get_figma_client() -> FigmaClient:
    global _figma_client
    if _figma_client is None:
        _figma_client = FigmaClient()
    return _figma_client


@router.get("/connections", response_model=list[FigmaConnectionRead])
def list_figma_connections(
    ctx: AuthContext = Depends(require_org_role(Role.VIEWER)),
    db: Session = Depends(get_db),
) -> list[FigmaConnectionRead]:
    rows = db.scalars(
        select(FigmaConnection)
        .where(FigmaConnection.organization_id == ctx.organization_id, FigmaConnection.deleted_at.is_(None))
        .order_by(FigmaConnection.created_at.desc())
    ).all()
    return [FigmaConnectionRead.model_validate(r) for r in rows]


@router.post("/connections", response_model=FigmaConnectionRead, status_code=status.HTTP_201_CREATED)
def connect_figma(
    payload: FigmaConnectionCreate,
    ctx: AuthContext = Depends(require_org_role(Role.ORGANIZATION_ADMIN)),
    db: Session = Depends(get_db),
    figma: FigmaClient = Depends(get_figma_client),
) -> FigmaConnectionRead:
    """Verify a Figma access token via /v1/me and store it encrypted at rest."""
    try:
        profile = figma.get_me(payload.access_token.strip())
    except FigmaIntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    account_name = payload.account_name or str(profile.get("handle") or profile.get("email") or "Figma Workspace")
    conn = FigmaConnection(
        organization_id=ctx.organization_id,
        account_name=account_name,
        account_email=profile.get("email"),
        encrypted_token=encrypt_figma_token(payload.access_token.strip()),
        status="active",
        created_by_user_id=ctx.user.id,
    )
    db.add(conn)
    db.flush()

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        action="integration.figma.connect",
        resource_type="figma_connection",
        resource_id=str(conn.id),
        metadata={"account_name": conn.account_name},
    )
    db.commit()
    db.refresh(conn)
    return FigmaConnectionRead.model_validate(conn)


@router.delete("/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def disconnect_figma(
    connection_id: uuid.UUID,
    ctx: AuthContext = Depends(require_org_role(Role.ORGANIZATION_ADMIN)),
    db: Session = Depends(get_db),
) -> None:
    conn = db.scalar(
        select(FigmaConnection).where(
            FigmaConnection.id == connection_id,
            FigmaConnection.organization_id == ctx.organization_id,
            FigmaConnection.deleted_at.is_(None),
        )
    )
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Figma connection not found")
    conn.deleted_at = datetime.now(UTC)
    db.commit()


@router.get("/connections/{connection_id}/files/{file_key}", response_model=FigmaFileInspectResponse)
def inspect_figma_file(
    connection_id: uuid.UUID,
    file_key: str,
    ctx: AuthContext = Depends(require_org_role(Role.DEVELOPER)),
    db: Session = Depends(get_db),
    figma: FigmaClient = Depends(get_figma_client),
) -> FigmaFileInspectResponse:
    """List top-level pages and frames inside a Figma file."""
    conn = db.scalar(
        select(FigmaConnection).where(
            FigmaConnection.id == connection_id,
            FigmaConnection.organization_id == ctx.organization_id,
            FigmaConnection.deleted_at.is_(None),
        )
    )
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Figma connection not found")

    token = decrypt_figma_token(conn.encrypted_token)
    try:
        file_data = figma.get_file(token, file_key, depth=3)
    except FigmaIntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    nodes: list[FigmaNodeSummary] = []

    def collect(node: dict[str, Any]) -> None:
        ntype = str(node.get("type", ""))
        if ntype in {"CANVAS", "FRAME", "COMPONENT", "COMPONENT_SET"} and node.get("id"):
            nodes.append(FigmaNodeSummary(id=str(node["id"]), name=str(node.get("name", "")), type=ntype))
        for child in node.get("children", []) or []:
            if isinstance(child, dict) and len(nodes) < 100:
                collect(child)

    doc = file_data.get("document") or {}
    if isinstance(doc, dict):
        collect(doc)

    return FigmaFileInspectResponse(
        file_key=file_key,
        file_name=str(file_data.get("name", file_key)),
        nodes=nodes,
    )


@router.post("/references", response_model=FigmaDesignReferenceRead, status_code=status.HTTP_201_CREATED)
def extract_figma_reference(
    payload: FigmaReferenceCreate,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    figma: FigmaClient = Depends(get_figma_client),
) -> FigmaDesignReferenceRead:
    """Extract structured design spec and component mappings from a Figma file/node."""
    project, _ = get_authorized_project(db, ctx, payload.project_id, Role.DEVELOPER)

    conn = db.scalar(
        select(FigmaConnection).where(
            FigmaConnection.id == payload.figma_connection_id,
            FigmaConnection.organization_id == ctx.organization_id,
            FigmaConnection.deleted_at.is_(None),
        )
    )
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Figma connection not found")

    token = decrypt_figma_token(conn.encrypted_token)
    try:
        file_data = figma.get_file(token, payload.file_key, depth=4)
        file_name = str(file_data.get("name", payload.file_key))
        target_node: dict[str, Any] = file_data.get("document") or {}
        screenshot_url: str | None = None

        if payload.node_id:
            node_resp = figma.get_nodes(token, payload.file_key, [payload.node_id])
            node_entry = (node_resp.get("nodes") or {}).get(payload.node_id)
            if not node_entry or not node_entry.get("document"):
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Figma node ID not found")
            target_node = node_entry["document"]
            try:
                img_resp = figma.get_node_images(token, payload.file_key, [payload.node_id])
                screenshot_url = (img_resp.get("images") or {}).get(payload.node_id)
            except FigmaIntegrationError:
                screenshot_url = None
    except FigmaIntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    comp_query = select(Component).where(Component.project_id == project.id)
    if payload.snapshot_id:
        comp_query = comp_query.where(Component.snapshot_id == payload.snapshot_id)
    existing_components = list(db.scalars(comp_query).all())

    extracted_spec, mappings = interpret_figma_node(target_node, existing_components)

    ref = FigmaDesignReference(
        organization_id=ctx.organization_id,
        project_id=project.id,
        figma_connection_id=conn.id,
        file_key=payload.file_key,
        file_name=file_name,
        node_id=payload.node_id,
        node_name=str(target_node.get("name", "")) if payload.node_id else file_name,
        screenshot_url=screenshot_url,
        extracted_spec=extracted_spec,
        mapped_components=mappings,
    )
    db.add(ref)
    db.flush()

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=project.id,
        actor_user_id=ctx.user.id,
        action="figma.reference.extract",
        resource_type="figma_design_reference",
        resource_id=str(ref.id),
        metadata={"file_key": payload.file_key, "node_id": payload.node_id},
    )
    db.commit()
    db.refresh(ref)
    return FigmaDesignReferenceRead.model_validate(ref)


@router.get("/references", response_model=list[FigmaDesignReferenceRead])
def list_figma_references(
    project_id: uuid.UUID | None = Query(default=None),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[FigmaDesignReferenceRead]:
    stmt = select(FigmaDesignReference).where(FigmaDesignReference.organization_id == ctx.organization_id)
    if project_id:
        get_authorized_project(db, ctx, project_id, Role.VIEWER)
        stmt = stmt.where(FigmaDesignReference.project_id == project_id)
    rows = db.scalars(stmt.order_by(FigmaDesignReference.created_at.desc())).all()
    authorized = [r for r in rows if _resolve_project_role(db, ctx, r.project_id) is not None]
    return [FigmaDesignReferenceRead.model_validate(r) for r in authorized]
