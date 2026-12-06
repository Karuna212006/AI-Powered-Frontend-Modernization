import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ExecuteTransformationRequest(BaseModel):
    cycle_feedback: str | None = Field(default=None, max_length=2000)


class FileChangeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cycle_id: uuid.UUID
    change_request_id: uuid.UUID
    file_path: str
    change_type: str
    additions: int
    deletions: int
    diff_object_key: str
    original_content: str
    modified_content: str
    policy_status: str
    created_at: datetime


class ExecutionArtifactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    change_request_id: uuid.UUID
    cycle_id: uuid.UUID
    artifact_type: str
    object_key: str
    content_type: str
    byte_size: int
    sha256: str
    created_at: datetime


class SecurityEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID | None
    change_request_id: uuid.UUID | None
    severity: str
    event_type: str
    violated_path: str | None
    details_json: dict[str, Any]
    created_at: datetime


class TransformationExecutionResponse(BaseModel):
    change_request_id: uuid.UUID
    cycle_id: uuid.UUID
    cycle_number: int
    status: str
    isolation_mode: str
    branch_name: str
    commit_sha: str | None
    policy_passed: bool
    file_changes: list[FileChangeRead]
    security_events: list[SecurityEventRead]
    artifacts: list[ExecutionArtifactRead]
