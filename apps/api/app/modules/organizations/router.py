import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import Role
from app.modules.audit.router import record_audit_log
from app.modules.auth.dependencies import AuthContext, get_auth_context, get_current_user_and_token, require_org_role
from app.modules.auth.models import User
from app.modules.organizations.models import Organization, OrganizationMember
from app.modules.organizations.schemas import (
    OrganizationCreate,
    OrganizationMemberAdd,
    OrganizationMemberRead,
    OrganizationMemberUpdate,
    OrganizationRead,
)

router = APIRouter(prefix="/organizations", tags=["organizations"])


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "org"
    return f"{base[:48]}-{uuid.uuid4().hex[:6]}"


@router.get("", response_model=list[OrganizationRead])
def list_my_organizations(
    user_and_claims: tuple[User, dict] = Depends(get_current_user_and_token),
    db: Session = Depends(get_db),
) -> list[OrganizationRead]:
    """List organizations the authenticated user belongs to."""
    user, _ = user_and_claims
    rows = db.scalars(
        select(Organization)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .where(OrganizationMember.user_id == user.id, Organization.deleted_at.is_(None))
        .order_by(Organization.created_at.asc())
    ).all()
    return [OrganizationRead.model_validate(row) for row in rows]


@router.post("", response_model=OrganizationRead, status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreate,
    user_and_claims: tuple[User, dict] = Depends(get_current_user_and_token),
    db: Session = Depends(get_db),
) -> OrganizationRead:
    """Create a new organization and assign the creator as Organization Owner."""
    user, _ = user_and_claims
    org = Organization(name=payload.name.strip(), slug=_slugify(payload.name), settings_json={})
    db.add(org)
    db.flush()

    db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role=Role.ORGANIZATION_OWNER.value))
    record_audit_log(
        db,
        organization_id=org.id,
        actor_user_id=user.id,
        action="organization.create",
        resource_type="organization",
        resource_id=str(org.id),
        metadata={"name": org.name},
    )
    db.commit()
    db.refresh(org)
    return OrganizationRead.model_validate(org)


@router.get("/current", response_model=OrganizationRead)
def get_current_organization(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> OrganizationRead:
    """Get details of the caller's active organization."""
    org = db.get(Organization, ctx.organization_id)
    if not org or org.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")
    return OrganizationRead.model_validate(org)


@router.get("/current/members", response_model=list[OrganizationMemberRead])
def list_organization_members(
    ctx: AuthContext = Depends(require_org_role(Role.VIEWER)),
    db: Session = Depends(get_db),
) -> list[OrganizationMemberRead]:
    """List members of the active organization."""
    rows = db.execute(
        select(OrganizationMember, User)
        .join(User, User.id == OrganizationMember.user_id)
        .where(OrganizationMember.organization_id == ctx.organization_id)
        .order_by(OrganizationMember.created_at.asc())
    ).all()
    return [
        OrganizationMemberRead(
            id=member.id,
            organization_id=member.organization_id,
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=member.role,
            created_at=member.created_at,
        )
        for member, user in rows
    ]


@router.post("/current/members", response_model=OrganizationMemberRead, status_code=status.HTTP_201_CREATED)
def add_organization_member(
    payload: OrganizationMemberAdd,
    ctx: AuthContext = Depends(require_org_role(Role.ORGANIZATION_ADMIN)),
    db: Session = Depends(get_db),
) -> OrganizationMemberRead:
    """Add an existing platform user to the active organization with an RBAC role."""
    if payload.role == Role.ORGANIZATION_OWNER and ctx.org_role != Role.ORGANIZATION_OWNER.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an Organization Owner can assign the Organization Owner role",
        )

    user = db.scalar(select(User).where(User.email == payload.email.lower().strip()))
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User with that email was not found")

    existing = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == ctx.organization_id,
            OrganizationMember.user_id == user.id,
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="User is already a member of this organization"
        )

    member = OrganizationMember(
        organization_id=ctx.organization_id,
        user_id=user.id,
        role=payload.role.value,
    )
    db.add(member)
    db.flush()

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        action="organization.member.add",
        resource_type="organization_member",
        resource_id=str(member.id),
        metadata={"target_user_id": str(user.id), "role": payload.role.value},
    )
    db.commit()
    db.refresh(member)

    return OrganizationMemberRead(
        id=member.id,
        organization_id=member.organization_id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=member.role,
        created_at=member.created_at,
    )


@router.patch("/current/members/{member_id}", response_model=OrganizationMemberRead)
def update_organization_member_role(
    member_id: uuid.UUID,
    payload: OrganizationMemberUpdate,
    ctx: AuthContext = Depends(require_org_role(Role.ORGANIZATION_ADMIN)),
    db: Session = Depends(get_db),
) -> OrganizationMemberRead:
    """Update a member's RBAC role within the active organization."""
    member = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.id == member_id,
            OrganizationMember.organization_id == ctx.organization_id,
        )
    )
    if not member:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization member not found")

    if (
        payload.role == Role.ORGANIZATION_OWNER or member.role == Role.ORGANIZATION_OWNER.value
    ) and ctx.org_role != Role.ORGANIZATION_OWNER.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an Organization Owner can modify Organization Owner assignments",
        )

    if member.role == Role.ORGANIZATION_OWNER.value and payload.role != Role.ORGANIZATION_OWNER:
        owner_count = db.scalar(
            select(func.count())
            .select_from(OrganizationMember)
            .where(
                OrganizationMember.organization_id == ctx.organization_id,
                OrganizationMember.role == Role.ORGANIZATION_OWNER.value,
            )
        )
        if (owner_count or 0) <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Organization must retain at least one Organization Owner",
            )

    previous_role = member.role
    member.role = payload.role.value
    user = db.get(User, member.user_id)
    assert user is not None

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        action="organization.member.role_update",
        resource_type="organization_member",
        resource_id=str(member.id),
        metadata={"previous_role": previous_role, "new_role": member.role},
    )
    db.commit()
    db.refresh(member)

    return OrganizationMemberRead(
        id=member.id,
        organization_id=member.organization_id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=member.role,
        created_at=member.created_at,
    )


@router.delete("/current/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_organization_member(
    member_id: uuid.UUID,
    ctx: AuthContext = Depends(require_org_role(Role.ORGANIZATION_ADMIN)),
    db: Session = Depends(get_db),
) -> None:
    """Remove a member from the active organization."""
    member = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.id == member_id,
            OrganizationMember.organization_id == ctx.organization_id,
        )
    )
    if not member:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization member not found")

    if member.role == Role.ORGANIZATION_OWNER.value:
        if ctx.org_role != Role.ORGANIZATION_OWNER.value:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot remove an Organization Owner")
        owner_count = db.scalar(
            select(func.count())
            .select_from(OrganizationMember)
            .where(
                OrganizationMember.organization_id == ctx.organization_id,
                OrganizationMember.role == Role.ORGANIZATION_OWNER.value,
            )
        )
        if (owner_count or 0) <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot remove the last Organization Owner",
            )

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        action="organization.member.remove",
        resource_type="organization_member",
        resource_id=str(member.id),
        metadata={"removed_user_id": str(member.user_id)},
    )
    db.delete(member)
    db.commit()
