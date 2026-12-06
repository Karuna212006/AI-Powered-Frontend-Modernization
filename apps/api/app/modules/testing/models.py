import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin


class TestRun(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Automated validation suite execution record inside a transformation cycle."""

    __tablename__ = "test_runs"
    __table_args__ = (
        Index("ix_test_runs_cr_cycle", "change_request_id", "cycle_id"),
        Index("ix_test_runs_org", "organization_id"),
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
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("transformation_cycles.id", ondelete="CASCADE"), nullable=False
    )
    suite_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    summary_json: Mapped[dict[str, Any]] = mapped_column(default=dict, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    artifacts: Mapped[list["TestArtifact"]] = relationship(back_populates="test_run", cascade="all, delete-orphan")


class TestArtifact(Base, UUIDPrimaryKeyMixin):
    """Log or report artifact emitted by a test run."""

    __tablename__ = "test_artifacts"
    __table_args__ = (Index("ix_test_artifacts_run", "test_run_id"),)

    test_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("test_runs.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    object_key: Mapped[str] = mapped_column(String(512), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), default="text/plain; charset=utf-8", nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )

    test_run: Mapped["TestRun"] = relationship(back_populates="artifacts")
