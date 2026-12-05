import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.schemas import PaginatedResponse
from app.core.security import ROLE_RANK, Role, has_minimum_role
from app.modules.audit.router import record_audit_log
from app.modules.auth.dependencies import AuthContext, get_auth_context, require_org_role
from app.modules.auth.models import User
from app.modules.organizations.models import OrganizationMember, Team, TeamMember
from app.modules.projects.models import Project, ProjectMember, ProjectPolicy
from app.modules.projects.schemas import (
    ProjectCreate,
    ProjectMemberAdd,
    ProjectMemberRead,
    ProjectPolicyRead,
    ProjectPolicyUpdate,
    ProjectRead,
    ProjectUpdate,
)

router = APIRouter(prefix="/projects", tags=["projects"])


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "project"
    return f"{base[:48]}-{uuid.uuid4().hex[:6]}"


def _user_team_ids(db: Session, org_id: uuid.UUID, user_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        db.scalars(
            select(TeamMember.team_id)
            .join(Team, Team.id == TeamMember.team_id)
            .where(
                TeamMember.user_id == user_id,
                Team.organization_id == org_id,
                Team.deleted_at.is_(None),
            )
        ).all()
    )


def _resolve_project_role(db: Session, ctx: AuthContext, project_id: uuid.UUID) -> Role | None:
    if has_minimum_role(ctx.org_role, Role.ORGANIZATION_ADMIN):
        return Role(ctx.org_role)

    team_ids = _user_team_ids(db, ctx.organization_id, ctx.user.id)
    conditions = [ProjectMember.user_id == ctx.user.id]
    if team_ids:
        conditions.append(ProjectMember.team_id.in_(team_ids))

    roles = db.scalars(
        select(ProjectMember.role).where(
            ProjectMember.project_id == project_id,
            or_(*conditions),
        )
    ).all()
    if not roles:
        return None
    best = max((Role(r) for r in roles), key=lambda r: ROLE_RANK[r])
    return best


def get_authorized_project(
    db: Session,
    ctx: AuthContext,
    project_id: uuid.UUID,
    min_role: Role = Role.VIEWER,
) -> tuple[Project, Role]:
    """Load an organization-scoped project and enforce project-level RBAC."""
    project = db.scalar(
        select(Project)
        .options(joinedload(Project.policy))
        .where(
            Project.id == project_id,
            Project.organization_id == ctx.organization_id,
            Project.deleted_at.is_(None),
        )
    )
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    effective_role = _resolve_project_role(db, ctx, project.id)
    if not effective_role:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to access this project")

    if not has_minimum_role(effective_role, min_role):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Requires at least {min_role.value} role on this project",
        )
    return project, effective_role


def _to_project_read(project: Project, effective_role: str | None) -> ProjectRead:
    return ProjectRead(
        id=project.id,
        organization_id=project.organization_id,
        name=project.name,
        slug=project.slug,
        description=project.description,
        default_framework=project.default_framework,
        status=project.status,
        effective_role=effective_role,
        policy_confirmed=bool(project.policy and project.policy.confirmed_at is not None),
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.get("", response_model=PaginatedResponse[ProjectRead])
def list_projects(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ProjectRead]:
    """List projects in the active organization that the current user is authorized to view."""
    projects = db.scalars(
        select(Project)
        .options(joinedload(Project.policy))
        .where(Project.organization_id == ctx.organization_id, Project.deleted_at.is_(None))
        .order_by(Project.created_at.desc())
    ).all()

    authorized: list[ProjectRead] = []
    for project in projects:
        role = _resolve_project_role(db, ctx, project.id)
        if role is not None:
            authorized.append(_to_project_read(project, role.value))

    total = len(authorized)
    return PaginatedResponse(
        items=authorized[offset : offset + limit],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    ctx: AuthContext = Depends(require_org_role(Role.PROJECT_ADMIN)),
    db: Session = Depends(get_db),
) -> ProjectRead:
    """Create a project inside the active organization with a default frontend-only policy."""
    project = Project(
        organization_id=ctx.organization_id,
        name=payload.name.strip(),
        slug=_slugify(payload.name),
        description=payload.description.strip() if payload.description else None,
        default_framework=payload.default_framework.strip(),
    )
    db.add(project)
    db.flush()

    policy = ProjectPolicy(project_id=project.id)
    db.add(policy)
    db.add(ProjectMember(project_id=project.id, user_id=ctx.user.id, role=Role.PROJECT_ADMIN.value))

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=project.id,
        actor_user_id=ctx.user.id,
        action="project.create",
        resource_type="project",
        resource_id=str(project.id),
        metadata={"name": project.name, "framework": project.default_framework},
    )
    db.commit()
    db.refresh(project)
    return _to_project_read(project, ctx.org_role)


@router.get("/{project_id}", response_model=ProjectRead)
def get_project(
    project_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProjectRead:
    """Retrieve a single authorized project."""
    project, role = get_authorized_project(db, ctx, project_id, Role.VIEWER)
    return _to_project_read(project, role.value)


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProjectRead:
    """Update project metadata (requires project_admin or higher)."""
    project, role = get_authorized_project(db, ctx, project_id, Role.PROJECT_ADMIN)
    if payload.name is not None:
        project.name = payload.name.strip()
    if payload.description is not None:
        project.description = payload.description.strip()
    if payload.status is not None:
        project.status = payload.status

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=project.id,
        actor_user_id=ctx.user.id,
        action="project.update",
        resource_type="project",
        resource_id=str(project.id),
    )
    db.commit()
    db.refresh(project)
    return _to_project_read(project, role.value)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: uuid.UUID,
    ctx: AuthContext = Depends(require_org_role(Role.ORGANIZATION_ADMIN)),
    db: Session = Depends(get_db),
) -> None:
    """Soft-delete a project (requires organization_admin or owner)."""
    project, _ = get_authorized_project(db, ctx, project_id, Role.ORGANIZATION_ADMIN)
    project.deleted_at = datetime.now(UTC)
    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=project.id,
        actor_user_id=ctx.user.id,
        action="project.delete",
        resource_type="project",
        resource_id=str(project.id),
    )
    db.commit()


@router.get("/{project_id}/members", response_model=list[ProjectMemberRead])
def list_project_members(
    project_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[ProjectMemberRead]:
    """List users and teams authorized on a project."""
    project, _ = get_authorized_project(db, ctx, project_id, Role.VIEWER)
    rows = db.scalars(select(ProjectMember).where(ProjectMember.project_id == project.id)).all()

    result: list[ProjectMemberRead] = []
    for row in rows:
        if row.user_id:
            user = db.get(User, row.user_id)
            if user:
                result.append(
                    ProjectMemberRead(
                        id=row.id,
                        project_id=row.project_id,
                        user_id=row.user_id,
                        team_id=None,
                        principal_name=user.full_name,
                        principal_email=user.email,
                        role=row.role,
                        created_at=row.created_at,
                    )
                )
        elif row.team_id:
            team = db.get(Team, row.team_id)
            if team:
                result.append(
                    ProjectMemberRead(
                        id=row.id,
                        project_id=row.project_id,
                        user_id=None,
                        team_id=row.team_id,
                        principal_name=f"Team: {team.name}",
                        principal_email=None,
                        role=row.role,
                        created_at=row.created_at,
                    )
                )
    return result


@router.post("/{project_id}/members", response_model=ProjectMemberRead, status_code=status.HTTP_201_CREATED)
def add_project_member(
    project_id: uuid.UUID,
    payload: ProjectMemberAdd,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProjectMemberRead:
    """Grant an organization user or team access to a project."""
    project, _ = get_authorized_project(db, ctx, project_id, Role.PROJECT_ADMIN)

    principal_name = ""
    principal_email: str | None = None

    if payload.user_id:
        org_member = db.scalar(
            select(OrganizationMember).where(
                OrganizationMember.organization_id == ctx.organization_id,
                OrganizationMember.user_id == payload.user_id,
            )
        )
        if not org_member:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User does not belong to the active organization",
            )
        existing = db.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == project.id, ProjectMember.user_id == payload.user_id
            )
        )
        if existing:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User is already assigned to project")
        user = db.get(User, payload.user_id)
        assert user is not None
        principal_name = user.full_name
        principal_email = user.email
    elif payload.team_id:
        team = db.scalar(
            select(Team).where(
                Team.id == payload.team_id,
                Team.organization_id == ctx.organization_id,
                Team.deleted_at.is_(None),
            )
        )
        if not team:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found in active organization")
        existing = db.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == project.id, ProjectMember.team_id == payload.team_id
            )
        )
        if existing:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Team is already assigned to project")
        principal_name = f"Team: {team.name}"

    pm = ProjectMember(
        project_id=project.id,
        user_id=payload.user_id,
        team_id=payload.team_id,
        role=payload.role.value,
    )
    db.add(pm)
    db.flush()

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=project.id,
        actor_user_id=ctx.user.id,
        action="project.member.add",
        resource_type="project_member",
        resource_id=str(pm.id),
        metadata={
            "user_id": str(payload.user_id) if payload.user_id else None,
            "team_id": str(payload.team_id) if payload.team_id else None,
            "role": pm.role,
        },
    )
    db.commit()
    db.refresh(pm)

    return ProjectMemberRead(
        id=pm.id,
        project_id=pm.project_id,
        user_id=pm.user_id,
        team_id=pm.team_id,
        principal_name=principal_name,
        principal_email=principal_email,
        role=pm.role,
        created_at=pm.created_at,
    )


@router.delete("/{project_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_project_member(
    project_id: uuid.UUID,
    member_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> None:
    """Remove a user or team assignment from a project."""
    project, _ = get_authorized_project(db, ctx, project_id, Role.PROJECT_ADMIN)
    pm = db.scalar(select(ProjectMember).where(ProjectMember.id == member_id, ProjectMember.project_id == project.id))
    if not pm:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project member not found")

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=project.id,
        actor_user_id=ctx.user.id,
        action="project.member.remove",
        resource_type="project_member",
        resource_id=str(pm.id),
    )
    db.delete(pm)
    db.commit()


@router.get("/{project_id}/policy", response_model=ProjectPolicyRead)
def get_project_policy(
    project_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProjectPolicyRead:
    """Get the frontend-only security enforcement policy for a project."""
    project, _ = get_authorized_project(db, ctx, project_id, Role.VIEWER)
    if not project.policy:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project policy not initialized")
    return ProjectPolicyRead.model_validate(project.policy)


@router.put("/{project_id}/policy", response_model=ProjectPolicyRead)
def update_project_policy(
    project_id: uuid.UUID,
    payload: ProjectPolicyUpdate,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProjectPolicyRead:
    """Update and confirm the frontend-only security policy for a project."""
    project, _ = get_authorized_project(db, ctx, project_id, Role.PROJECT_ADMIN)
    policy = project.policy
    if not policy:
        policy = ProjectPolicy(project_id=project.id)
        db.add(policy)

    policy.allowed_paths = payload.allowed_paths
    policy.restricted_paths = payload.restricted_paths
    policy.permissions = payload.permissions.model_dump()
    policy.delivery = payload.delivery.model_dump()
    if payload.confirm_policy:
        policy.confirmed_by_user_id = ctx.user.id
        policy.confirmed_at = datetime.now(UTC)

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=project.id,
        actor_user_id=ctx.user.id,
        action="project.policy.update",
        resource_type="project_policy",
        resource_id=str(project.id),
        metadata={"confirmed": payload.confirm_policy, "allowed_paths": payload.allowed_paths},
    )
    db.commit()
    db.refresh(policy)
    return ProjectPolicyRead.model_validate(policy)
