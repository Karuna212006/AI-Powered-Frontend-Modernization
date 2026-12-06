import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import Role
from app.modules.audit.router import record_audit_log
from app.modules.auth.dependencies import AuthContext
from app.modules.projects.router import get_authorized_project


class MCPServerModule(StrEnum):
    GITHUB = "github"
    REPO_ANALYSIS = "repo_analysis"
    FIGMA = "figma"
    TRANSFORMATION = "transformation"
    TESTING = "testing"
    REVIEW = "review"


class MCPToolDefinition(BaseModel):
    server: MCPServerModule
    name: str
    description: str
    read_only: bool
    timeout_seconds: int = 30
    required_role: Role = Role.DEVELOPER
    implemented_phase: str


MCP_TOOL_CATALOG: list[MCPToolDefinition] = [
    # GitHub MCP
    MCPToolDefinition(
        server=MCPServerModule.GITHUB,
        name="get_repository",
        description="Fetch GitHub repository metadata",
        read_only=True,
        implemented_phase="Phase 2",
    ),
    MCPToolDefinition(
        server=MCPServerModule.GITHUB,
        name="get_branch",
        description="Fetch branch head SHA and protection",
        read_only=True,
        implemented_phase="Phase 2",
    ),
    MCPToolDefinition(
        server=MCPServerModule.GITHUB,
        name="get_tree",
        description="List snapshot repository file tree",
        read_only=True,
        implemented_phase="Phase 2",
    ),
    MCPToolDefinition(
        server=MCPServerModule.GITHUB,
        name="get_file",
        description="Read file from isolated snapshot",
        read_only=True,
        implemented_phase="Phase 2",
    ),
    MCPToolDefinition(
        server=MCPServerModule.GITHUB,
        name="create_branch",
        description="Create transformation branch",
        read_only=False,
        implemented_phase="Phase 2/8",
    ),
    MCPToolDefinition(
        server=MCPServerModule.GITHUB,
        name="commit_changes",
        description="Commit policy-validated diff",
        read_only=False,
        implemented_phase="Phase 2/8",
    ),
    MCPToolDefinition(
        server=MCPServerModule.GITHUB,
        name="get_diff",
        description="Generate unified git diff",
        read_only=True,
        implemented_phase="Phase 2",
    ),
    MCPToolDefinition(
        server=MCPServerModule.GITHUB,
        name="create_pull_request",
        description="Open PR for human review",
        read_only=False,
        implemented_phase="Phase 8",
    ),
    MCPToolDefinition(
        server=MCPServerModule.GITHUB,
        name="get_pull_request",
        description="Retrieve PR status and reviews",
        read_only=True,
        implemented_phase="Phase 8",
    ),
    # Repository Analysis MCP
    MCPToolDefinition(
        server=MCPServerModule.REPO_ANALYSIS,
        name="detect_framework",
        description="Detect frontend framework and build stack",
        read_only=True,
        implemented_phase="Phase 3",
    ),
    MCPToolDefinition(
        server=MCPServerModule.REPO_ANALYSIS,
        name="list_components",
        description="List AST-discovered components",
        read_only=True,
        implemented_phase="Phase 3",
    ),
    MCPToolDefinition(
        server=MCPServerModule.REPO_ANALYSIS,
        name="get_component",
        description="Retrieve component AST metadata",
        read_only=True,
        implemented_phase="Phase 3",
    ),
    MCPToolDefinition(
        server=MCPServerModule.REPO_ANALYSIS,
        name="get_props",
        description="Retrieve TypeScript props schema",
        read_only=True,
        implemented_phase="Phase 3",
    ),
    MCPToolDefinition(
        server=MCPServerModule.REPO_ANALYSIS,
        name="find_usages",
        description="Find parent component consumers",
        read_only=True,
        implemented_phase="Phase 3",
    ),
    MCPToolDefinition(
        server=MCPServerModule.REPO_ANALYSIS,
        name="get_dependencies",
        description="Find child component dependencies",
        read_only=True,
        implemented_phase="Phase 3",
    ),
    MCPToolDefinition(
        server=MCPServerModule.REPO_ANALYSIS,
        name="find_tests",
        description="Find matching unit/integration tests",
        read_only=True,
        implemented_phase="Phase 3",
    ),
    MCPToolDefinition(
        server=MCPServerModule.REPO_ANALYSIS,
        name="get_design_tokens",
        description="Retrieve extracted CSS design tokens",
        read_only=True,
        implemented_phase="Phase 3",
    ),
    # Figma MCP
    MCPToolDefinition(
        server=MCPServerModule.FIGMA,
        name="get_file",
        description="Retrieve Figma file structure",
        read_only=True,
        implemented_phase="Phase 4",
    ),
    MCPToolDefinition(
        server=MCPServerModule.FIGMA,
        name="get_node",
        description="Retrieve specific Figma node tree",
        read_only=True,
        implemented_phase="Phase 4",
    ),
    MCPToolDefinition(
        server=MCPServerModule.FIGMA,
        name="get_children",
        description="Inspect Figma frame child nodes",
        read_only=True,
        implemented_phase="Phase 4",
    ),
    MCPToolDefinition(
        server=MCPServerModule.FIGMA,
        name="get_styles",
        description="Retrieve Figma color/text styles",
        read_only=True,
        implemented_phase="Phase 4",
    ),
    MCPToolDefinition(
        server=MCPServerModule.FIGMA,
        name="get_variables",
        description="Retrieve Figma design variables",
        read_only=True,
        implemented_phase="Phase 4",
    ),
    MCPToolDefinition(
        server=MCPServerModule.FIGMA,
        name="get_screenshot",
        description="Render Figma node PNG snapshot",
        read_only=True,
        implemented_phase="Phase 4",
    ),
    # Transformation MCP (Execution in Phase 6)
    MCPToolDefinition(
        server=MCPServerModule.TRANSFORMATION,
        name="create_workspace",
        description="Provision isolated sandbox workspace",
        read_only=False,
        implemented_phase="Phase 6",
    ),
    MCPToolDefinition(
        server=MCPServerModule.TRANSFORMATION,
        name="modify_component",
        description="Apply AST/LLM edit to authorized component",
        read_only=False,
        implemented_phase="Phase 6",
    ),
    MCPToolDefinition(
        server=MCPServerModule.TRANSFORMATION,
        name="create_component",
        description="Create new authorized frontend component",
        read_only=False,
        implemented_phase="Phase 6",
    ),
    MCPToolDefinition(
        server=MCPServerModule.TRANSFORMATION,
        name="run_codemod",
        description="Execute jscodeshift/ts-morph codemod",
        read_only=False,
        implemented_phase="Phase 6",
    ),
    MCPToolDefinition(
        server=MCPServerModule.TRANSFORMATION,
        name="validate_paths",
        description="Enforce frontend-only project path policy",
        read_only=True,
        implemented_phase="Phase 5/6",
    ),
    MCPToolDefinition(
        server=MCPServerModule.TRANSFORMATION,
        name="get_diff",
        description="Inspect workspace patch diff",
        read_only=True,
        implemented_phase="Phase 6",
    ),
    MCPToolDefinition(
        server=MCPServerModule.TRANSFORMATION,
        name="restore_snapshot",
        description="Revert workspace to base commit SHA",
        read_only=False,
        implemented_phase="Phase 6",
    ),
    # Testing MCP (Execution in Phase 7)
    MCPToolDefinition(
        server=MCPServerModule.TESTING,
        name="run_typecheck",
        description="Execute tsc --noEmit in sandbox",
        read_only=True,
        implemented_phase="Phase 7",
    ),
    MCPToolDefinition(
        server=MCPServerModule.TESTING,
        name="run_lint",
        description="Execute ESLint in sandbox",
        read_only=True,
        implemented_phase="Phase 7",
    ),
    MCPToolDefinition(
        server=MCPServerModule.TESTING,
        name="run_build",
        description="Execute production Vite build",
        read_only=True,
        implemented_phase="Phase 7",
    ),
    MCPToolDefinition(
        server=MCPServerModule.TESTING,
        name="run_unit_tests",
        description="Execute Vitest/RTL suite",
        read_only=True,
        implemented_phase="Phase 7",
    ),
    MCPToolDefinition(
        server=MCPServerModule.TESTING,
        name="run_playwright",
        description="Execute Playwright E2E tests",
        read_only=True,
        implemented_phase="Phase 7",
    ),
    MCPToolDefinition(
        server=MCPServerModule.TESTING,
        name="run_storybook",
        description="Build/verify Storybook stories",
        read_only=True,
        implemented_phase="Phase 7",
    ),
    MCPToolDefinition(
        server=MCPServerModule.TESTING,
        name="run_accessibility",
        description="Run automated WCAG/Axe checks",
        read_only=True,
        implemented_phase="Phase 7",
    ),
    MCPToolDefinition(
        server=MCPServerModule.TESTING,
        name="capture_screenshot",
        description="Capture multi-viewport screenshots",
        read_only=True,
        implemented_phase="Phase 7",
    ),
    # Review MCP (Execution in Phase 7-8)
    MCPToolDefinition(
        server=MCPServerModule.REVIEW,
        name="get_original_preview",
        description="Retrieve baseline screenshot artifact",
        read_only=True,
        implemented_phase="Phase 7",
    ),
    MCPToolDefinition(
        server=MCPServerModule.REVIEW,
        name="get_modified_preview",
        description="Retrieve modified screenshot artifact",
        read_only=True,
        implemented_phase="Phase 7",
    ),
    MCPToolDefinition(
        server=MCPServerModule.REVIEW,
        name="compare_screenshots",
        description="Compute pixel & layout difference",
        read_only=True,
        implemented_phase="Phase 7",
    ),
    MCPToolDefinition(
        server=MCPServerModule.REVIEW,
        name="generate_summary",
        description="Generate structured transformation summary",
        read_only=True,
        implemented_phase="Phase 8",
    ),
    MCPToolDefinition(
        server=MCPServerModule.REVIEW,
        name="get_validation_report",
        description="Aggregate test & visual validation report",
        read_only=True,
        implemented_phase="Phase 8",
    ),
    MCPToolDefinition(
        server=MCPServerModule.REVIEW,
        name="generate_pr_description",
        description="Generate PR markdown with evidence",
        read_only=True,
        implemented_phase="Phase 8",
    ),
]


class MCPInvocationRequest(BaseModel):
    server: MCPServerModule
    tool_name: str
    project_id: uuid.UUID
    workflow_id: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)


class MCPInvocationResult(BaseModel):
    server: MCPServerModule
    tool_name: str
    status: str
    executed_at: datetime
    output: dict[str, Any]


class MCPGateway:
    """Controlled MCP router enforcing schemas, project ownership, role permissions, and audit logging."""

    def __init__(self) -> None:
        self._catalog = {(tool.server, tool.name): tool for tool in MCP_TOOL_CATALOG}

    def list_tools(self) -> list[MCPToolDefinition]:
        return list(MCP_TOOL_CATALOG)

    def authorize_and_log(
        self,
        db: Session,
        *,
        ctx: AuthContext,
        request: MCPInvocationRequest,
        agent_allowed_tools: set[tuple[MCPServerModule, str]] | None = None,
    ) -> MCPToolDefinition:
        tool = self._catalog.get((request.server, request.tool_name))
        if not tool:
            raise ValueError(f"Unknown MCP tool: {request.server}.{request.tool_name}")

        if agent_allowed_tools is not None and (request.server, request.tool_name) not in agent_allowed_tools:
            raise PermissionError(f"Agent is not permitted to invoke {request.server}.{request.tool_name}")

        get_authorized_project(db, ctx, request.project_id, tool.required_role)

        record_audit_log(
            db,
            organization_id=ctx.organization_id,
            project_id=request.project_id,
            actor_user_id=ctx.user.id,
            action="mcp.tool.authorize",
            resource_type="mcp_tool",
            resource_id=f"{request.server}.{request.tool_name}",
            metadata={"workflow_id": request.workflow_id, "read_only": tool.read_only},
        )
        return tool
