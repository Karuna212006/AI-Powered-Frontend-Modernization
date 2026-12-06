import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class FigmaConnectionCreate(BaseModel):
    access_token: str = Field(min_length=10, max_length=512)
    account_name: str | None = Field(default=None, max_length=200)


class FigmaConnectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    account_name: str
    account_email: str | None
    status: str
    created_at: datetime


class FigmaNodeSummary(BaseModel):
    id: str
    name: str
    type: str


class FigmaFileInspectResponse(BaseModel):
    file_key: str
    file_name: str
    nodes: list[FigmaNodeSummary]


class FigmaReferenceCreate(BaseModel):
    project_id: uuid.UUID
    figma_connection_id: uuid.UUID
    file_key: str = Field(min_length=4, max_length=120)
    node_id: str | None = Field(default=None, max_length=120)
    snapshot_id: uuid.UUID | None = None


class FigmaDesignReferenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    figma_connection_id: uuid.UUID | None
    file_key: str
    file_name: str
    node_id: str | None
    node_name: str | None
    screenshot_url: str | None
    extracted_spec: dict[str, Any]
    mapped_components: list[dict[str, Any]]
    created_at: datetime
