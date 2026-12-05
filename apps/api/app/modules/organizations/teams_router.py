import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import Role
from app.modules.audit.router import record_audit_log
from app.modules.auth.dependencies import AuthContext, require_org_role
from app.modules.auth.models import User
from app.modules.organizations.models import OrganizationMember, Team, TeamMember
from app.modules.organizations.schemas import TeamCreate, TeamMemberAdd, TeamMemberRead, TeamRead

router = APIRouter(prefix="/teams", tags=["teams"])


@router.get("", response_model=list[TeamRead])
def list_teams(
    ctx: AuthContext = Depends(require_org_role(Role.VIEWER)),
    db: Session = Depends(get_db),
) -> list[TeamRead]:
    """List teams inside the active organization."""
    rows = db.execute(
        select(Team, func.count(TeamMember.id))
        .outerjoin(TeamMember, TeamMember.team_id == Team.id)
        .where(Team.organization_id == ctx.organization_id, Team.deleted_at.is_(None))
        .group_by(Team.id)
        .order_by(Team.created_at.asc())
    ).all()
    return [
        TeamRead(
            id=team.id,
            organization_id=team.organization_id,
            name=team.name,
            description=team.description,
            member_count=count,
            created_at=team.created_at,
        )
        for team, count in rows
    ]


@router.post("", response_model=TeamRead, status_code=status.HTTP_201_CREATED)
def create_team(
    payload: TeamCreate,
    ctx: AuthContext = Depends(require_org_role(Role.ORGANIZATION_ADMIN)),
    db: Session = Depends(get_db),
) -> TeamRead:
    """Create a team in the active organization."""
    existing = db.scalar(
        select(Team).where(
            Team.organization_id == ctx.organization_id,
            Team.name == payload.name.strip(),
            Team.deleted_at.is_(None),
        )
    )
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A team with that name already exists")

    team = Team(
        organization_id=ctx.organization_id,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
    )
    db.add(team)
    db.flush()

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        action="team.create",
        resource_type="team",
        resource_id=str(team.id),
        metadata={"name": team.name},
    )
    db.commit()
    db.refresh(team)

    return TeamRead(
        id=team.id,
        organization_id=team.organization_id,
        name=team.name,
        description=team.description,
        member_count=0,
        created_at=team.created_at,
    )


@router.get("/{team_id}/members", response_model=list[TeamMemberRead])
def list_team_members(
    team_id: uuid.UUID,
    ctx: AuthContext = Depends(require_org_role(Role.VIEWER)),
    db: Session = Depends(get_db),
) -> list[TeamMemberRead]:
    """List members of a team belonging to the active organization."""
    team = db.scalar(
        select(Team).where(
            Team.id == team_id,
            Team.organization_id == ctx.organization_id,
            Team.deleted_at.is_(None),
        )
    )
    if not team:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found")

    rows = db.execute(
        select(TeamMember, User)
        .join(User, User.id == TeamMember.user_id)
        .where(TeamMember.team_id == team.id)
        .order_by(TeamMember.created_at.asc())
    ).all()
    return [
        TeamMemberRead(
            id=tm.id,
            team_id=tm.team_id,
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=tm.role,
            created_at=tm.created_at,
        )
        for tm, user in rows
    ]


@router.post("/{team_id}/members", response_model=TeamMemberRead, status_code=status.HTTP_201_CREATED)
def add_team_member(
    team_id: uuid.UUID,
    payload: TeamMemberAdd,
    ctx: AuthContext = Depends(require_org_role(Role.ORGANIZATION_ADMIN)),
    db: Session = Depends(get_db),
) -> TeamMemberRead:
    """Assign an organization member to a team."""
    team = db.scalar(
        select(Team).where(
            Team.id == team_id,
            Team.organization_id == ctx.organization_id,
            Team.deleted_at.is_(None),
        )
    )
    if not team:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found")

    org_member = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == ctx.organization_id,
            OrganizationMember.user_id == payload.user_id,
        )
    )
    if not org_member:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User must belong to the active organization before joining a team",
        )

    existing = db.scalar(select(TeamMember).where(TeamMember.team_id == team.id, TeamMember.user_id == payload.user_id))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User is already in this team")

    tm = TeamMember(team_id=team.id, user_id=payload.user_id, role=payload.role.value)
    db.add(tm)
    db.flush()

    user = db.get(User, payload.user_id)
    assert user is not None

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        action="team.member.add",
        resource_type="team_member",
        resource_id=str(tm.id),
        metadata={"team_id": str(team.id), "user_id": str(user.id), "role": tm.role},
    )
    db.commit()
    db.refresh(tm)

    return TeamMemberRead(
        id=tm.id,
        team_id=tm.team_id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=tm.role,
        created_at=tm.created_at,
    )


@router.delete("/{team_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_team_member(
    team_id: uuid.UUID,
    user_id: uuid.UUID,
    ctx: AuthContext = Depends(require_org_role(Role.ORGANIZATION_ADMIN)),
    db: Session = Depends(get_db),
) -> None:
    """Remove a user from a team in the active organization."""
    team = db.scalar(
        select(Team).where(
            Team.id == team_id,
            Team.organization_id == ctx.organization_id,
            Team.deleted_at.is_(None),
        )
    )
    if not team:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found")

    tm = db.scalar(select(TeamMember).where(TeamMember.team_id == team.id, TeamMember.user_id == user_id))
    if not tm:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team member not found")

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        action="team.member.remove",
        resource_type="team_member",
        resource_id=str(tm.id),
        metadata={"team_id": str(team.id), "user_id": str(user_id)},
    )
    db.delete(tm)
    db.commit()
