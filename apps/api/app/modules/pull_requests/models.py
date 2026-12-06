from typing import Any
import uuid

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin


class PullRequest(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """GitHub Pull Request created for mandatory human review."""

    __tablename__ = "pull_requests"
    __table_args__ = (
        Index("ix_pull_requests_org_project", "organization_id", "project_id"),
        Index("ix_pull_requests_cr", "change_request_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    change_request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("change_requests.id", ondelete="CASCADE"), nullable=False
    )
    repository_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False
    )
    pr_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    branch_name: Mapped[str] = mapped_column(String(255), nullable=False)
    base_branch: Mapped[str] = mapped_column(String(255), nullable=False)
    base_commit_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    head_commit_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="open", nullable=False)
    mergeable_state: Mapped[str] = mapped_column(String(64), default="unknown", nullable=False)
    changed_files_summary: Mapped[list[dict[str, Any]]] = mapped_column(default=list, nullable=False)
    test_summary: Mapped[dict[str, Any]] = mapped_column(default=dict, nullable=False)
    visual_summary: Mapped[dict[str, Any]] = mapped_column(default=dict, nullable=False)
    risk_assessment: Mapped[str] = mapped_column(String(32), default="medium", nullable=False)

    approvals: Mapped[list["Approval"]] = relationship(
        back_populates="pull_request", cascade="all, delete-orphan"
    )


class Approval(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Human review decision cryptographically/record-bound to exact commit SHA."""

    __tablename__ = "approvals"
    __table_args__ = (
        Index("ix_approvals_pr_sha", "pull_request_id", "reviewed_commit_sha"),
        Index("ix_approvals_cr", "change_request_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    pull_request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("pull_requests.id", ondelete="CASCADE"), nullable=False
    )
    change_request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("change_requests.id", ondelete="CASCADE"), nullable=False
    )
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_commit_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[str] = mapped_column(String(40), nullable=False)  # approved | changes_requested | rejected
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_valid: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    pull_request: Mapped["PullRequest"] = relationship(back_populates="approvals")
