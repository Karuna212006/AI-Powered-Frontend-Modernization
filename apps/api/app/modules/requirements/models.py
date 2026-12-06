import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ChangeRequest(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Developer frontend transformation request with structured specification and impact analysis."""

    __tablename__ = "change_requests"
    __table_args__ = (
        Index("ix_change_requests_org_project", "organization_id", "project_id"),
        Index("ix_change_requests_status", "status"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("repository_snapshots.id", ondelete="SET NULL"), nullable=True
    )
    figma_reference_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("figma_design_references.id", ondelete="SET NULL"), nullable=True
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    target_component_names: Mapped[list[str]] = mapped_column(default=list, nullable=False)
    acceptance_criteria: Mapped[list[str]] = mapped_column(default=list, nullable=False)
    constraints: Mapped[list[str]] = mapped_column(default=list, nullable=False)
    structured_spec: Mapped[dict[str, Any]] = mapped_column(default=dict, nullable=False)
    ambiguities: Mapped[list[str]] = mapped_column(default=list, nullable=False)
    impact_analysis: Mapped[dict[str, Any]] = mapped_column(default=dict, nullable=False)
    clarification_needed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    base_commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="Submitted", nullable=False)
    temporal_workflow_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    max_cycles: Mapped[int] = mapped_column(Integer, default=3, nullable=False)

    plans: Mapped[list["TransformationPlan"]] = relationship(
        back_populates="change_request", cascade="all, delete-orphan"
    )
    cycles: Mapped[list["TransformationCycle"]] = relationship(
        back_populates="change_request", cascade="all, delete-orphan"
    )


class TransformationPlan(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Policy-validated transformation execution plan for a change request cycle."""

    __tablename__ = "transformation_plans"
    __table_args__ = (Index("ix_plans_change_req", "change_request_id", "cycle_number"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    change_request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("change_requests.id", ondelete="CASCADE"), nullable=False
    )
    cycle_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    plan_json: Mapped[dict[str, Any]] = mapped_column(default=dict, nullable=False)
    policy_validated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    policy_violations: Mapped[list[str]] = mapped_column(default=list, nullable=False)

    change_request: Mapped["ChangeRequest"] = relationship(back_populates="plans")


class TransformationCycle(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Tracks each bounded transformation cycle (1..3) separately from repair attempts."""

    __tablename__ = "transformation_cycles"
    __table_args__ = (Index("ix_cycles_change_req", "change_request_id", "cycle_number"),)

    change_request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("change_requests.id", ondelete="CASCADE"), nullable=False
    )
    cycle_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="planned", nullable=False)
    repair_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    change_request: Mapped["ChangeRequest"] = relationship(back_populates="cycles")


class ExecutionJob(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Individual specialized agent execution step inside a transformation cycle."""

    __tablename__ = "execution_jobs"
    __table_args__ = (Index("ix_exec_jobs_cycle", "cycle_id"),)

    cycle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("transformation_cycles.id", ondelete="CASCADE"), nullable=False
    )
    agent_name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="completed", nullable=False)
    output_summary: Mapped[dict[str, Any]] = mapped_column(default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkflowEvent(Base, UUIDPrimaryKeyMixin):
    """Event timeline emitted during requirement analysis, planning, and workflow states."""

    __tablename__ = "workflow_events"
    __table_args__ = (Index("ix_workflow_events_req", "change_request_id", "created_at"),)

    change_request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("change_requests.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ModelUsage(Base, UUIDPrimaryKeyMixin):
    """Tracks LLM token usage and estimated cost per organization/project/request."""

    __tablename__ = "model_usage"
    __table_args__ = (Index("ix_model_usage_org", "organization_id", "created_at"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    change_request_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("change_requests.id", ondelete="SET NULL"), nullable=True
    )
    provider: Mapped[str] = mapped_column(String(80), nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
