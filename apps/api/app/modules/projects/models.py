import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.core.security import Role


def default_allowed_paths() -> list[str]:
    return [
        "frontend/src/components/**",
        "frontend/src/pages/**",
        "frontend/src/layouts/**",
        "frontend/src/styles/**",
        "frontend/src/assets/**",
        "frontend/src/tests/**",
        "src/components/**",
        "src/pages/**",
    ]


def default_restricted_paths() -> list[str]:
    return [
        "backend/**",
        "database/**",
        "infrastructure/**",
        "deployment/**",
        ".github/workflows/**",
    ]


def default_policy_permissions() -> dict[str, Any]:
    return {
        "create_components": True,
        "modify_components": True,
        "delete_components": False,
        "modify_backend": False,
        "modify_infrastructure": False,
    }


def default_delivery_policy() -> dict[str, Any]:
    return {
        "automatic_pr_creation": True,
        "automatic_merge": False,
        "human_approval_required": True,
        "max_transformation_cycles": 3,
    }


class Project(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Organization-scoped frontend transformation project."""

    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("organization_id", "slug", name="uq_project_org_slug"),
        Index("ix_projects_org_status", "organization_id", "status"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_framework: Mapped[str] = mapped_column(String(64), default="react-ts-vite", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)

    members: Mapped[list["ProjectMember"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    policy: Mapped["ProjectPolicy | None"] = relationship(
        back_populates="project", uselist=False, cascade="all, delete-orphan"
    )


class ProjectMember(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Explicit user or team authorization on a project."""

    __tablename__ = "project_members"
    __table_args__ = (
        Index("ix_project_members_project_user", "project_id", "user_id"),
        Index("ix_project_members_project_team", "project_id", "team_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    team_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=True
    )
    role: Mapped[str] = mapped_column(String(50), default=Role.DEVELOPER.value, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="members")


class ProjectPolicy(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Frontend-only security enforcement policy for a project."""

    __tablename__ = "project_policies"

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    allowed_paths: Mapped[list[str]] = mapped_column(default=default_allowed_paths, nullable=False)
    restricted_paths: Mapped[list[str]] = mapped_column(default=default_restricted_paths, nullable=False)
    permissions: Mapped[dict[str, Any]] = mapped_column(default=default_policy_permissions, nullable=False)
    delivery: Mapped[dict[str, Any]] = mapped_column(default=default_delivery_policy, nullable=False)
    confirmed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped["Project"] = relationship(back_populates="policy")
