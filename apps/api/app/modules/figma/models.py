import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin


class FigmaConnection(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    """Organization-scoped authorized Figma API connection (encrypted token stored at rest)."""

    __tablename__ = "figma_connections"
    __table_args__ = (Index("ix_figma_connections_org", "organization_id"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    account_name: Mapped[str] = mapped_column(String(200), nullable=False)
    account_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    encrypted_token: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="active", nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class FigmaDesignReference(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Extracted Figma file/node design specification attached to a project."""

    __tablename__ = "figma_design_references"
    __table_args__ = (Index("ix_figma_refs_project", "project_id"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    figma_connection_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("figma_connections.id", ondelete="SET NULL"), nullable=True
    )
    file_key: Mapped[str] = mapped_column(String(120), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    node_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    node_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    screenshot_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    extracted_spec: Mapped[dict[str, Any]] = mapped_column(default=dict, nullable=False)
    mapped_components: Mapped[list[dict[str, Any]]] = mapped_column(default=list, nullable=False)
