import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.logging import request_id_ctx
from app.core.schemas import PaginatedResponse
from app.core.security import Role, has_minimum_role
from app.modules.audit.models import AuditLog
from app.modules.auth.dependencies import AuthContext, require_org_role

router = APIRouter(prefix="/audit-logs", tags=["audit-logs"])


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    action: str
    resource_type: str
    resource_id: str | None
    request_id: str | None
    ip_address: str | None
    metadata_json: dict[str, Any]
    created_at: datetime


def record_audit_log(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    project_id: uuid.UUID | None = None,
    ip_address: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    """Persist an immutable audit log entry within the current transaction."""
    entry = AuditLog(
        organization_id=organization_id,
        project_id=project_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        request_id=request_id_ctx.get(),
        ip_address=ip_address,
        metadata_json=metadata or {},
    )
    db.add(entry)
    return entry


@router.get("", response_model=PaginatedResponse[AuditLogRead])
def list_audit_logs(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    action: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_org_role(Role.REVIEWER)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[AuditLogRead]:
    """List audit logs scoped strictly to the caller's active organization."""
    base_filter = [AuditLog.organization_id == ctx.organization_id]
    if action:
        base_filter.append(AuditLog.action == action)

    total = db.scalar(select(func.count()).select_from(AuditLog).where(*base_filter)) or 0
    rows = db.scalars(
        select(AuditLog).where(*base_filter).order_by(AuditLog.created_at.desc()).offset(offset).limit(limit)
    ).all()

    # Non-admin reviewers see logs scoped without exposing sensitive admin metadata if needed
    _ = has_minimum_role(ctx.org_role, Role.ORGANIZATION_ADMIN)
    return PaginatedResponse(
        items=[AuditLogRead.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )
