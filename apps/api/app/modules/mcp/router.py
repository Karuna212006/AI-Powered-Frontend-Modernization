from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.agents.llm_gateway import LLMGateway
from app.modules.agents.specialists import SPECIALIZED_AGENTS, AgentDefinition, validate_paths_against_policy
from app.modules.auth.dependencies import AuthContext, get_auth_context
from app.modules.mcp.gateway import (
    MCPGateway,
    MCPInvocationRequest,
    MCPInvocationResult,
    MCPServerModule,
    MCPToolDefinition,
)
from app.modules.projects.router import get_authorized_project
from app.modules.repo_intel.models import Component

router = APIRouter(prefix="/mcp", tags=["mcp"])

_mcp_gateway = MCPGateway()
_llm_gateway = LLMGateway()


@router.get("/tools", response_model=list[MCPToolDefinition])
def list_mcp_tools(_ctx: AuthContext = Depends(get_auth_context)) -> list[MCPToolDefinition]:
    """List all registered MCP tool modules, permissions, and phase availability."""
    return _mcp_gateway.list_tools()


@router.get("/agents", response_model=list[AgentDefinition])
def list_agents(_ctx: AuthContext = Depends(get_auth_context)) -> list[AgentDefinition]:
    """List specialized Pydantic agents and their explicit MCP tool permissions."""
    return list(SPECIALIZED_AGENTS)


@router.get("/llm-status")
def get_llm_gateway_status(_ctx: AuthContext = Depends(get_auth_context)) -> dict:
    """Return LiteLLM gateway configuration status."""
    return _llm_gateway.status()


@router.post("/invoke", response_model=MCPInvocationResult)
def invoke_mcp_tool(
    payload: MCPInvocationRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> MCPInvocationResult:
    """Authorized controlled invocation of Phase 1-5 read-only and policy-validation MCP tools."""
    try:
        _mcp_gateway.authorize_and_log(db, ctx=ctx, request=payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    output: dict = {}
    if payload.server == MCPServerModule.REPO_ANALYSIS and payload.tool_name == "list_components":
        comps = db.scalars(select(Component).where(Component.project_id == payload.project_id).limit(100)).all()
        output = {
            "components": [
                {"id": str(c.id), "name": c.name, "file_path": c.file_path, "category": c.category} for c in comps
            ]
        }
    elif payload.server == MCPServerModule.TRANSFORMATION and payload.tool_name == "validate_paths":
        project, _ = get_authorized_project(db, ctx, payload.project_id)
        paths = [str(p) for p in payload.arguments.get("paths", [])]
        allowed, violations = validate_paths_against_policy(paths, project.policy)
        output = {"allowed": allowed, "violations": violations}
    else:
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=(
                f"Direct MCP invocation for {payload.server}.{payload.tool_name} "
                "is executed via its dedicated workflow/service in its target phase."
            ),
        )

    db.commit()
    return MCPInvocationResult(
        server=payload.server,
        tool_name=payload.tool_name,
        status="completed",
        executed_at=datetime.now(UTC),
        output=output,
    )
