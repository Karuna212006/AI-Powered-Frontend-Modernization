import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ChangeRequestCreate(BaseModel):
    project_id: uuid.UUID
    snapshot_id: uuid.UUID | None = None
    figma_reference_id: uuid.UUID | None = None
    title: str = Field(min_length=3, max_length=240)
    description: str = Field(min_length=5, max_length=5000)
    target_component_names: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    max_cycles: int = Field(default=3, ge=1, le=5)


class TransformationPlanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    change_request_id: uuid.UUID
    cycle_number: int
    plan_json: dict[str, Any]
    policy_validated: bool
    policy_violations: list[str]
    created_at: datetime


class ExecutionJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cycle_id: uuid.UUID
    agent_name: str
    status: str
    output_summary: dict[str, Any]
    error_message: str | None
    started_at: datetime | None
    finished_at: datetime | None


class TransformationCycleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    change_request_id: uuid.UUID
    cycle_number: int
    status: str
    repair_attempts: int
    summary: str | None
    created_at: datetime


class WorkflowEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    change_request_id: uuid.UUID
    event_type: str
    payload_json: dict[str, Any]
    created_at: datetime


class ChangeRequestRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    snapshot_id: uuid.UUID | None
    figma_reference_id: uuid.UUID | None
    title: str
    description: str
    target_component_names: list[str]
    acceptance_criteria: list[str]
    constraints: list[str]
    structured_spec: dict[str, Any]
    ambiguities: list[str]
    impact_analysis: dict[str, Any]
    clarification_needed: bool
    base_commit_sha: str | None
    status: str
    temporal_workflow_id: str | None
    max_cycles: int
    created_at: datetime
    updated_at: datetime


class ChangeRequestDetailRead(ChangeRequestRead):
    plans: list[TransformationPlanRead] = []
    cycles: list[TransformationCycleRead] = []
    jobs: list[ExecutionJobRead] = []
    events: list[WorkflowEventRead] = []
