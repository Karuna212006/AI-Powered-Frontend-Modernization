import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import get_settings

_password_hasher = PasswordHasher()


class Role(StrEnum):
    """Enterprise RBAC role hierarchy."""

    ORGANIZATION_OWNER = "organization_owner"
    ORGANIZATION_ADMIN = "organization_admin"
    PROJECT_ADMIN = "project_admin"
    DEVELOPER = "developer"
    REVIEWER = "reviewer"
    VIEWER = "viewer"


ROLE_RANK: dict[Role, int] = {
    Role.VIEWER: 10,
    Role.REVIEWER: 20,
    Role.DEVELOPER: 30,
    Role.PROJECT_ADMIN: 40,
    Role.ORGANIZATION_ADMIN: 50,
    Role.ORGANIZATION_OWNER: 60,
}


def has_minimum_role(actual: Role | str, required: Role) -> bool:
    """Check whether actual role satisfies the required minimum role rank."""
    try:
        actual_role = Role(actual)
    except ValueError:
        return False
    return ROLE_RANK[actual_role] >= ROLE_RANK[required]


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against its Argon2 hash."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except VerifyMismatchError:
        return False


def create_token(
    subject: str,
    token_type: str,
    expires_delta: timedelta,
    organization_id: str | None = None,
    jti: str | None = None,
) -> tuple[str, str, datetime]:
    """Create a signed JWT and return (token, jti, expires_at)."""
    settings = get_settings()
    now = datetime.now(UTC)
    expires_at = now + expires_delta
    token_jti = jti or str(uuid.uuid4())
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "jti": token_jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    if organization_id:
        payload["org_id"] = organization_id
    encoded = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return encoded, token_jti, expires_at


def decode_token(token: str) -> dict[str, Any]:
    """Decode and validate a signed JWT."""
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
