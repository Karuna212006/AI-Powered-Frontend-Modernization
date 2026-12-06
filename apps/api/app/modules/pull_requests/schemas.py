import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class PullRequestCreateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=300)
    base_branch: str | None = Field(default=None, min_length=1, max_length=255)


class ApprovalCreateRequest(BaseModel):
    decision: Literal["approved", "changes_requested", "rejected"]
    comment: str | None = Field(default=None, max_length=2000)


class ApprovalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    pull_request_id: uuid.UUID
    change_request_id: uuid.UUID
    reviewer_user_id: uuid.UUID | None
    reviewed_commit_sha: str
    decision: str
    comment: str | None
    is_valid: bool
    created_at: datetime


class PullRequestRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    project_id: uuid.UUID
    change_request_id: uuid.UUID
    repository_id: uuid.UUID
    pr_number: int
    title: str
    description: str
    branch_name: str
    base_branch: str
    base_commit_sha: str
    head_commit_sha: str
    url: str
    status: str
    mergeable_state: str
    changed_files_summary: list[dict[str, Any]]
    test_summary: dict[str, Any]
    visual_summary: dict[str, Any]
    risk_assessment: str
    created_at: datetime
    updated_at: datetime
    approvals: list[ApprovalRead] = []


class FileChangeEvidenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cycle_id: uuid.UUID
    file_path: str
    change_type: str
    additions: int
    deletions: int
    original_content: str
    modified_content: str
    policy_status: str


class TestEvidenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cycle_id: uuid.UUID
    suite_type: str
    status: str
    summary_json: dict[str, Any]
    duration_ms: int
    created_at: datetime


class VisualEvidenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    cycle_id: uuid.UUID
    viewport: str
    width: int
    height: int
    pixel_diff_ratio: float
    threshold: float
    passed: bool
    notes: str | None


class PullRequestDetailRead(PullRequestRead):
    file_changes: list[FileChangeEvidenceRead] = []
    test_runs: list[TestEvidenceRead] = []
    visual_comparisons: list[VisualEvidenceRead] = []


class RemoteReviewComment(BaseModel):
    id: int
    author: str | None = None
    body: str
    path: str | None = None
    commit_id: str | None = None
    created_at: str | None = None


class PullRequestSyncResponse(BaseModel):
    pull_request: PullRequestRead
    invalidated_approvals_count: int
    review_comments: list[RemoteReviewComment]
