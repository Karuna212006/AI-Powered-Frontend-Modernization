import re
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.redis_client import get_redis_store
from app.core.security import (
    Role,
    create_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.modules.audit.router import record_audit_log
from app.modules.auth.dependencies import (
    AuthContext,
    get_active_session_by_jti,
    get_auth_context,
    get_current_user_and_token,
)
from app.modules.auth.models import User, UserSession
from app.modules.auth.schemas import (
    AuthTokenResponse,
    LoginRequest,
    MeResponse,
    OrganizationSummary,
    RefreshRequest,
    RegisterRequest,
    SwitchOrganizationRequest,
    UserRead,
)
from app.modules.organizations.models import Organization, OrganizationMember

router = APIRouter(prefix="/auth", tags=["auth"])


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "org"
    return f"{base[:48]}-{uuid.uuid4().hex[:6]}"


def _list_user_orgs(db: Session, user_id: uuid.UUID) -> list[OrganizationSummary]:
    rows = db.execute(
        select(Organization.id, Organization.name, Organization.slug, OrganizationMember.role)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .where(OrganizationMember.user_id == user_id, Organization.deleted_at.is_(None))
        .order_by(Organization.created_at.asc())
    ).all()
    return [OrganizationSummary(id=row.id, name=row.name, slug=row.slug, role=row.role) for row in rows]


def _issue_session_tokens(
    db: Session,
    *,
    user: User,
    active_org_id: uuid.UUID | None,
    request: Request,
) -> AuthTokenResponse:
    settings = get_settings()
    access_delta = timedelta(minutes=settings.access_token_expire_minutes)
    refresh_delta = timedelta(days=settings.refresh_token_expire_days)

    org_id_str = str(active_org_id) if active_org_id else None
    access_token, _, _ = create_token(str(user.id), "access", access_delta, organization_id=org_id_str)
    refresh_token, refresh_jti, refresh_exp = create_token(
        str(user.id), "refresh", refresh_delta, organization_id=org_id_str
    )

    session = UserSession(
        user_id=user.id,
        active_organization_id=active_org_id,
        refresh_token_jti=refresh_jti,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent", "")[:512],
        expires_at=refresh_exp,
    )
    db.add(session)
    db.flush()

    orgs = _list_user_orgs(db, user.id)
    return AuthTokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in_seconds=int(access_delta.total_seconds()),
        active_organization_id=active_org_id,
        user=UserRead.model_validate(user),
        organizations=orgs,
    )


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)) -> AuthTokenResponse:
    """Register a new user and bootstrap their initial organization as Organization Owner."""
    settings = get_settings()
    if not settings.allow_public_registration:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Registration is disabled")

    normalized_email = payload.email.lower().strip()
    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered")

    user = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.flush()

    org = Organization(
        name=payload.organization_name.strip(),
        slug=_slugify(payload.organization_name),
        settings_json={"created_via": "self_registration"},
    )
    db.add(org)
    db.flush()

    membership = OrganizationMember(
        organization_id=org.id,
        user_id=user.id,
        role=Role.ORGANIZATION_OWNER.value,
    )
    db.add(membership)

    record_audit_log(
        db,
        organization_id=org.id,
        actor_user_id=user.id,
        action="auth.register",
        resource_type="user",
        resource_id=str(user.id),
        ip_address=request.client.host if request.client else None,
        metadata={"organization_slug": org.slug},
    )

    tokens = _issue_session_tokens(db, user=user, active_org_id=org.id, request=request)
    db.commit()
    return tokens


@router.post("/login", response_model=AuthTokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> AuthTokenResponse:
    """Authenticate user credentials and create an organization-scoped session."""
    normalized_email = payload.email.lower().strip()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is disabled")

    orgs = _list_user_orgs(db, user.id)
    active_org_id: uuid.UUID | None = None
    if payload.organization_id:
        if not any(org.id == payload.organization_id for org in orgs):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of selected organization")
        active_org_id = payload.organization_id
    elif orgs:
        active_org_id = orgs[0].id

    if active_org_id:
        record_audit_log(
            db,
            organization_id=active_org_id,
            actor_user_id=user.id,
            action="auth.login",
            resource_type="session",
            ip_address=request.client.host if request.client else None,
        )

    tokens = _issue_session_tokens(db, user=user, active_org_id=active_org_id, request=request)
    db.commit()
    return tokens


@router.post("/refresh", response_model=AuthTokenResponse)
def refresh_tokens(payload: RefreshRequest, request: Request, db: Session = Depends(get_db)) -> AuthTokenResponse:
    """Rotate refresh token and issue a fresh access/refresh token pair."""
    try:
        claims = decode_token(payload.refresh_token)
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token") from exc

    if claims.get("type") != "refresh":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type")

    jti = str(claims.get("jti", ""))
    session = get_active_session_by_jti(db, jti)
    if not session or session.expires_at.replace(tzinfo=UTC) < datetime.now(UTC):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired or revoked")

    user = db.get(User, session.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive")

    # Revoke old refresh session and rotate
    session.revoked_at = datetime.now(UTC)
    tokens = _issue_session_tokens(db, user=user, active_org_id=session.active_organization_id, request=request)
    db.commit()
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    user_and_claims: tuple[User, dict] = Depends(get_current_user_and_token),
    db: Session = Depends(get_db),
) -> None:
    """Revoke current access token JTI and active user sessions."""
    user, claims = user_and_claims
    jti = str(claims.get("jti", ""))
    exp = int(claims.get("exp", 0))
    ttl = max(exp - int(datetime.now(UTC).timestamp()), 1)
    if jti:
        get_redis_store().revoke_jti(jti, ttl)

    org_id_raw = claims.get("org_id")
    if org_id_raw:
        try:
            org_id = uuid.UUID(str(org_id_raw))
            record_audit_log(
                db,
                organization_id=org_id,
                actor_user_id=user.id,
                action="auth.logout",
                resource_type="session",
            )
            db.commit()
        except ValueError:
            pass


@router.get("/me", response_model=MeResponse)
def get_me(
    user_and_claims: tuple[User, dict] = Depends(get_current_user_and_token),
    db: Session = Depends(get_db),
) -> MeResponse:
    """Return authenticated user profile, organizations, and active organization role."""
    user, claims = user_and_claims
    orgs = _list_user_orgs(db, user.id)
    active_org_id: uuid.UUID | None = None
    active_role: str | None = None

    raw_org = claims.get("org_id")
    if raw_org:
        try:
            candidate = uuid.UUID(str(raw_org))
            matched = next((o for o in orgs if o.id == candidate), None)
            if matched:
                active_org_id = matched.id
                active_role = matched.role
        except ValueError:
            pass

    return MeResponse(
        user=UserRead.model_validate(user),
        active_organization_id=active_org_id,
        active_role=active_role,
        organizations=orgs,
    )


@router.post("/switch-organization", response_model=AuthTokenResponse)
def switch_organization(
    payload: SwitchOrganizationRequest,
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Switch active organization context after verifying server-side membership."""
    membership = db.scalar(
        select(OrganizationMember)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .where(
            OrganizationMember.organization_id == payload.organization_id,
            OrganizationMember.user_id == ctx.user.id,
            Organization.deleted_at.is_(None),
        )
    )
    if not membership:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of target organization")

    record_audit_log(
        db,
        organization_id=payload.organization_id,
        actor_user_id=ctx.user.id,
        action="auth.switch_organization",
        resource_type="organization",
        resource_id=str(payload.organization_id),
    )
    tokens = _issue_session_tokens(db, user=ctx.user, active_org_id=payload.organization_id, request=request)
    db.commit()
    return tokens
