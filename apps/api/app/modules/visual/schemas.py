import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RunVisualComparisonRequest(BaseModel):
    threshold: float = Field(default=0.05, ge=0.0, le=1.0)


class VisualComparisonRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    change_request_id: uuid.UUID
    cycle_id: uuid.UUID
    viewport: str
    width: int
    height: int
    baseline_object_key: str
    modified_object_key: str
    diff_object_key: str
    pixel_diff_ratio: float
    threshold: float
    layout_metrics: dict[str, Any]
    passed: bool
    notes: str | None
    created_at: datetime


class VisualComparisonSummaryResponse(BaseModel):
    change_request_id: uuid.UUID
    cycle_id: uuid.UUID
    status: str
    all_passed: bool
    comparisons: list[VisualComparisonRead]
