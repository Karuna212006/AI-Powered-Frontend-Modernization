import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class GitHubStatusResponse(BaseModel):
    configured: bool
    has_app_id: bool
    has_private_key: bool
    has_webhook_secret: bool
    api_base_url: str


class GitHubConnectionCreate(BaseModel):
    installation_id: int = Field(gt=0)


class IntegrationConnectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    provider: str
    installation_id: int
    account_login: str
    account_type: str
    status: str
    metadata_json: dict[str, Any]
    created_at: datetime


class GitHubRemoteRepositoryRead(BaseModel):
    github_repo_id: int
    owner: str
    name: str
    full_name: str
    default_branch: str
    clone_url: str
    is_private: bool
    description: str | None = None
