import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class TestArtifactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    test_run_id: uuid.UUID
    name: str
    object_key: str
    content_type: str
    byte_size: int
    created_at: datetime


class TestRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    change_request_id: uuid.UUID
    cycle_id: uuid.UUID
    suite_type: str
    status: str
    summary_json: dict[str, Any]
    duration_ms: int
    created_at: datetime
    artifacts: list[TestArtifactRead] = []


class TestExecutionSummaryResponse(BaseModel):
    change_request_id: uuid.UUID
    cycle_id: uuid.UUID
    status: str
    all_passed: bool
    runs: list[TestRunRead]
