import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Component(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """AST-discovered frontend component indexed from a repository snapshot."""

    __tablename__ = "components"
    __table_args__ = (
        UniqueConstraint("snapshot_id", "file_path", "name", name="uq_component_snapshot_file_name"),
        Index("ix_components_snapshot_name", "snapshot_id", "name"),
        Index("ix_components_project_name", "project_id", "name"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("repository_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    framework: Mapped[str] = mapped_column(String(64), default="react", nullable=False)
    export_type: Mapped[str] = mapped_column(String(32), default="named", nullable=False)
    category: Mapped[str] = mapped_column(String(32), default="component", nullable=False)
    props_type_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    props_schema: Mapped[list[dict[str, Any]]] = mapped_column(default=list, nullable=False)
    hooks: Mapped[list[str]] = mapped_column(default=list, nullable=False)
    imports: Mapped[list[str]] = mapped_column(default=list, nullable=False)
    styles: Mapped[list[str]] = mapped_column(default=list, nullable=False)
    test_files: Mapped[list[str]] = mapped_column(default=list, nullable=False)
    last_commit_sha: Mapped[str] = mapped_column(String(64), nullable=False)


class ComponentDependency(Base, UUIDPrimaryKeyMixin):
    """Directed dependency edge between two discovered components in a snapshot."""

    __tablename__ = "component_dependencies"
    __table_args__ = (
        UniqueConstraint(
            "snapshot_id",
            "source_component_id",
            "target_component_id",
            "dependency_type",
            name="uq_component_dep_edge",
        ),
        Index("ix_component_deps_source", "source_component_id"),
        Index("ix_component_deps_target", "target_component_id"),
    )

    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("repository_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    source_component_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("components.id", ondelete="CASCADE"), nullable=False
    )
    target_component_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("components.id", ondelete="CASCADE"), nullable=False
    )
    dependency_type: Mapped[str] = mapped_column(String(40), default="renders", nullable=False)


class DesignToken(Base, UUIDPrimaryKeyMixin):
    """Design token extracted from repository CSS/theme definitions."""

    __tablename__ = "design_tokens"
    __table_args__ = (Index("ix_design_tokens_snapshot", "snapshot_id", "category"),)

    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("repository_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    token_name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[str] = mapped_column(String(512), nullable=False)
    source_path: Mapped[str] = mapped_column(String(1024), nullable=False)
