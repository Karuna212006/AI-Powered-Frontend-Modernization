import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.security import Role


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    default_framework: str = Field(default="react-ts-vite", max_length=64)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    status: str | None = Field(default=None, pattern="^(active|archived)$")


class ProjectPolicyPermissions(BaseModel):
    create_components: bool = True
    modify_components: bool = True
    delete_components: bool = False
    modify_backend: bool = False
    modify_infrastructure: bool = False

    @model_validator(mode="after")
    def enforce_frontend_only(self) -> "ProjectPolicyPermissions":
        if self.modify_backend or self.modify_infrastructure:
            raise ValueError("Frontend-only enforcement prohibits modify_backend and modify_infrastructure")
        return self


class ProjectDeliveryPolicy(BaseModel):
    automatic_pr_creation: bool = True
    automatic_merge: bool = False
    human_approval_required: bool = True
    max_transformation_cycles: int = Field(default=3, ge=1, le=5)

    @model_validator(mode="after")
    def enforce_human_approval(self) -> "ProjectDeliveryPolicy":
        if self.automatic_merge or not self.human_approval_required:
            raise ValueError("Human approval is mandatory; automatic_merge cannot be enabled")
        return self


class ProjectPolicyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    allowed_paths: list[str]
    restricted_paths: list[str]
    permissions: dict
    delivery: dict
    confirmed_by_user_id: uuid.UUID | None
    confirmed_at: datetime | None
    updated_at: datetime


class ProjectPolicyUpdate(BaseModel):
    allowed_paths: list[str] = Field(min_length=1)
    restricted_paths: list[str] = Field(min_length=1)
    permissions: ProjectPolicyPermissions
    delivery: ProjectDeliveryPolicy
    confirm_policy: bool = True

    @model_validator(mode="after")
    def reject_path_traversal(self) -> "ProjectPolicyUpdate":
        for path in [*self.allowed_paths, *self.restricted_paths]:
            if ".." in path or path.startswith("/") or path.startswith("\\"):
                raise ValueError(f"Invalid policy path pattern: {path}")
        return self


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    slug: str
    description: str | None
    default_framework: str
    status: str
    effective_role: str | None = None
    policy_confirmed: bool = False
    created_at: datetime
    updated_at: datetime


class ProjectMemberAdd(BaseModel):
    user_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    role: Role = Role.DEVELOPER

    @model_validator(mode="after")
    def exactly_one_principal(self) -> "ProjectMemberAdd":
        if bool(self.user_id) == bool(self.team_id):
            raise ValueError("Specify exactly one of user_id or team_id")
        return self


class ProjectMemberRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    user_id: uuid.UUID | None
    team_id: uuid.UUID | None
    principal_name: str
    principal_email: str | None = None
    role: str
    created_at: datetime
