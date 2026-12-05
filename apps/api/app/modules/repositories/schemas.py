import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RepositoryConnectRequest(BaseModel):
    project_id: uuid.UUID
    integration_connection_id: uuid.UUID
    owner: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)


class RepositorySnapshotRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    repository_id: uuid.UUID
    commit_sha: str
    branch: str
    status: str
    file_count: int
    error_message: str | None
    indexed_at: datetime | None
    created_at: datetime


class RepositoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    integration_connection_id: uuid.UUID | None
    provider: str
    github_repo_id: int
    owner: str
    name: str
    full_name: str
    default_branch: str
    is_private: bool
    framework_metadata: dict[str, Any]
    last_synced_at: datetime | None
    created_at: datetime
    latest_snapshot: RepositorySnapshotRead | None = None


class BranchRead(BaseModel):
    name: str
    commit_sha: str
    protected: bool = False


class CommitRead(BaseModel):
    sha: str
    message: str
    author_name: str
    authored_at: str | None = None


class SnapshotCreateRequest(BaseModel):
    branch: str | None = Field(default=None, max_length=255)


class RepositoryFileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    snapshot_id: uuid.UUID
    file_path: str
    language: str | None
    sha256: str
    byte_size: int


class FileContentResponse(BaseModel):
    snapshot_id: uuid.UUID
    file_path: str
    content: str
