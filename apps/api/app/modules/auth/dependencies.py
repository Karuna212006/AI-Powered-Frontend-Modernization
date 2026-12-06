import uuid
from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db, set_tenant_rls_context
from app.core.redis_client import get_redis_store
from app.core.security import Role, decode_token, has_minimum_role
from app.modules.auth.models import User, UserSession
from app.modules.organizations.models import Organization, OrganizationMember

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthContext:
    user: User
    organization_id: uuid.UUID
    org_role: str
    token_jti: str


def get_current_user_and_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> tuple[User, dict]:
    """Validate bearer JWT, check revocation list, and return active user + token claims."""
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authentication credentials",
        )
    try:
        claims = decode_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
        ) from exc

    if claims.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type")

    jti = claims.get("jti", "")
    if not jti or get_redis_store().is_jti_revoked(jti):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token has been revoked")

    try:
        user_id = uuid.UUID(str(claims["sub"]))
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token subject") from exc

    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive or not found")

    request.state.user_id = str(user.id)
    return user, claims


def get_auth_context(
    request: Request,
    user_and_claims: tuple[User, dict] = Depends(get_current_user_and_token),
    db: Session = Depends(get_db),
) -> AuthContext:
    """Resolve and verify active organization membership server-side."""
    user, claims = user_and_claims
    header_org_id = request.headers.get("X-Organization-Id")
    raw_org_id = header_org_id or claims.get("org_id")
    if not raw_org_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active organization selected for this session",
        )

    try:
        org_id = uuid.UUID(str(raw_org_id))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid organization ID") from exc

    membership = db.scalar(
        select(OrganizationMember)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .where(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == user.id,
            Organization.deleted_at.is_(None),
        )
    )
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access the requested organization",
        )

    set_tenant_rls_context(db, org_id)

    return AuthContext(
        user=user,
        organization_id=org_id,
        org_role=membership.role,
        token_jti=str(claims["jti"]),
    )


def require_org_role(minimum_role: Role):
    """Dependency factory requiring a minimum organization RBAC role."""

    def _checker(ctx: AuthContext = Depends(get_auth_context)) -> AuthContext:
        if not has_minimum_role(ctx.org_role, minimum_role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires at least {minimum_role.value} role",
            )
        return ctx

    return _checker


def get_active_session_by_jti(db: Session, jti: str) -> UserSession | None:
    return db.scalar(select(UserSession).where(UserSession.refresh_token_jti == jti, UserSession.revoked_at.is_(None)))
