import json
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import Role
from app.modules.audit.router import record_audit_log
from app.modules.auth.dependencies import AuthContext, get_auth_context, require_org_role
from app.modules.integrations.github_client import GitHubAppService, GitHubIntegrationError
from app.modules.integrations.models import IntegrationConnection
from app.modules.integrations.schemas import (
    GitHubConnectionCreate,
    GitHubRemoteRepositoryRead,
    GitHubStatusResponse,
    IntegrationConnectionRead,
)

router = APIRouter(prefix="/integrations/github", tags=["integrations"])
webhooks_router = APIRouter(prefix="/webhooks", tags=["webhooks"])

_github_service: GitHubAppService | None = None


def get_github_service() -> GitHubAppService:
    global _github_service
    if _github_service is None:
        _github_service = GitHubAppService()
    return _github_service


@router.get("/status", response_model=GitHubStatusResponse)
def github_configuration_status(
    _ctx: AuthContext = Depends(get_auth_context),
    gh: GitHubAppService = Depends(get_github_service),
) -> GitHubStatusResponse:
    """Return whether GitHub App credentials are configured on the control plane."""
    return GitHubStatusResponse(**gh.configuration_status())


@router.get("/connections", response_model=list[IntegrationConnectionRead])
def list_github_connections(
    ctx: AuthContext = Depends(require_org_role(Role.VIEWER)),
    db: Session = Depends(get_db),
) -> list[IntegrationConnectionRead]:
    """List GitHub App installation connections for the active organization."""
    rows = db.scalars(
        select(IntegrationConnection)
        .where(
            IntegrationConnection.organization_id == ctx.organization_id,
            IntegrationConnection.provider == "github",
            IntegrationConnection.deleted_at.is_(None),
        )
        .order_by(IntegrationConnection.created_at.desc())
    ).all()
    return [IntegrationConnectionRead.model_validate(r) for r in rows]


@router.post("/connections", response_model=IntegrationConnectionRead, status_code=status.HTTP_201_CREATED)
def connect_github_installation(
    payload: GitHubConnectionCreate,
    ctx: AuthContext = Depends(require_org_role(Role.ORGANIZATION_ADMIN)),
    db: Session = Depends(get_db),
    gh: GitHubAppService = Depends(get_github_service),
) -> IntegrationConnectionRead:
    """Verify a GitHub App installation via GitHub API and bind it to the active organization."""
    existing = db.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.organization_id == ctx.organization_id,
            IntegrationConnection.provider == "github",
            IntegrationConnection.installation_id == payload.installation_id,
            IntegrationConnection.deleted_at.is_(None),
        )
    )
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Installation is already connected")

    try:
        installation = gh.get_installation(payload.installation_id)
    except GitHubIntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    account = installation.get("account") or {}
    conn = IntegrationConnection(
        organization_id=ctx.organization_id,
        provider="github",
        installation_id=payload.installation_id,
        account_login=str(account.get("login", f"installation-{payload.installation_id}")),
        account_type=str(account.get("type", "Organization")),
        status="suspended" if installation.get("suspended_at") else "active",
        metadata_json={
            "app_slug": installation.get("app_slug"),
            "repository_selection": installation.get("repository_selection"),
            "permissions": installation.get("permissions", {}),
        },
        created_by_user_id=ctx.user.id,
    )
    db.add(conn)
    db.flush()

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        action="integration.github.connect",
        resource_type="integration_connection",
        resource_id=str(conn.id),
        metadata={"installation_id": payload.installation_id, "account_login": conn.account_login},
    )
    db.commit()
    db.refresh(conn)
    return IntegrationConnectionRead.model_validate(conn)


@router.get("/connections/{connection_id}/repositories", response_model=list[GitHubRemoteRepositoryRead])
def list_connection_repositories(
    connection_id: uuid.UUID,
    ctx: AuthContext = Depends(require_org_role(Role.DEVELOPER)),
    db: Session = Depends(get_db),
    gh: GitHubAppService = Depends(get_github_service),
) -> list[GitHubRemoteRepositoryRead]:
    """List repositories accessible to the connected GitHub App installation."""
    conn = db.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.id == connection_id,
            IntegrationConnection.organization_id == ctx.organization_id,
            IntegrationConnection.deleted_at.is_(None),
        )
    )
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integration connection not found")

    try:
        repos = gh.list_installation_repositories(conn.installation_id)
    except GitHubIntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return [
        GitHubRemoteRepositoryRead(
            github_repo_id=int(repo["id"]),
            owner=str(repo["owner"]["login"]),
            name=str(repo["name"]),
            full_name=str(repo["full_name"]),
            default_branch=str(repo.get("default_branch", "main")),
            clone_url=str(repo["clone_url"]),
            is_private=bool(repo.get("private", True)),
            description=repo.get("description"),
        )
        for repo in repos
    ]


@router.delete("/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def disconnect_github_installation(
    connection_id: uuid.UUID,
    ctx: AuthContext = Depends(require_org_role(Role.ORGANIZATION_ADMIN)),
    db: Session = Depends(get_db),
) -> None:
    """Soft-delete a GitHub App installation connection from the active organization."""
    conn = db.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.id == connection_id,
            IntegrationConnection.organization_id == ctx.organization_id,
            IntegrationConnection.deleted_at.is_(None),
        )
    )
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integration connection not found")

    conn.deleted_at = datetime.now(UTC)
    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        action="integration.github.disconnect",
        resource_type="integration_connection",
        resource_id=str(conn.id),
    )
    db.commit()


@webhooks_router.post("/github", status_code=status.HTTP_202_ACCEPTED)
async def github_webhook(
    request: Request,
    x_github_event: str = Header(default=""),
    x_hub_signature_256: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Verify GitHub App webhook HMAC-SHA256 signature and synchronize installation state."""
    body = await request.body()
    secret = get_settings().github_webhook_secret
    if not GitHubAppService.verify_webhook_signature(body, x_hub_signature_256, secret):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook signature")

    payload = json.loads(body.decode("utf-8"))
    if x_github_event == "installation":
        action = payload.get("action")
        installation_id = payload.get("installation", {}).get("id")
        if installation_id is not None:
            connections = db.scalars(
                select(IntegrationConnection).where(
                    IntegrationConnection.installation_id == int(installation_id),
                    IntegrationConnection.deleted_at.is_(None),
                )
            ).all()
            for conn in connections:
                if action in {"suspend"}:
                    conn.status = "suspended"
                elif action in {"unsuspend"}:
                    conn.status = "active"
                elif action in {"deleted"}:
                    conn.deleted_at = datetime.now(UTC)
            db.commit()

    return {"status": "accepted", "event": x_github_event or "unknown"}
