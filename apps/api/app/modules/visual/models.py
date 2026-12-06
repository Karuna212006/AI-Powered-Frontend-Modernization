import uuid
from typing import Any

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin


class VisualComparison(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Multi-viewport visual regression and layout comparison result."""

    __tablename__ = "visual_comparisons"
    __table_args__ = (
        Index("ix_visual_comp_cr_cycle", "change_request_id", "cycle_id"),
        Index("ix_visual_comp_org", "organization_id"),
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
    viewport: Mapped[str] = mapped_column(String(32), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    baseline_object_key: Mapped[str] = mapped_column(String(512), nullable=False)
    modified_object_key: Mapped[str] = mapped_column(String(512), nullable=False)
    diff_object_key: Mapped[str] = mapped_column(String(512), nullable=False)
    pixel_diff_ratio: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    threshold: Mapped[float] = mapped_column(Float, default=0.05, nullable=False)
    layout_metrics: Mapped[dict[str, Any]] = mapped_column(default=dict, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
