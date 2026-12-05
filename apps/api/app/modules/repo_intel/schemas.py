import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class ComponentSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    snapshot_id: uuid.UUID
    name: str
    file_path: str
    framework: str
    export_type: str
    category: str
    props_type_name: str | None
    props_schema: list[dict[str, Any]]
    hooks: list[str]
    imports: list[str]
    styles: list[str]
    test_files: list[str]
    last_commit_sha: str
    created_at: datetime


class RelatedComponentRef(BaseModel):
    id: uuid.UUID
    name: str
    file_path: str
    dependency_type: str


class ComponentDetailRead(ComponentSummaryRead):
    dependencies: list[RelatedComponentRef]
    usages: list[RelatedComponentRef]
    is_shared: bool


class SnapshotAnalysisResponse(BaseModel):
    snapshot_id: uuid.UUID
    commit_sha: str
    framework_metadata: dict[str, Any]
    components_count: int
    dependencies_count: int
    tokens_count: int


class GraphNodeRead(BaseModel):
    id: str
    name: str
    file_path: str
    category: str
    export_type: str
    consumer_count: int


class GraphEdgeRead(BaseModel):
    id: str
    source: str
    target: str
    dependency_type: str


class ComponentGraphResponse(BaseModel):
    snapshot_id: uuid.UUID
    nodes: list[GraphNodeRead]
    edges: list[GraphEdgeRead]


class DesignTokenRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    snapshot_id: uuid.UUID
    token_name: str
    category: str
    value: str
    source_path: str
