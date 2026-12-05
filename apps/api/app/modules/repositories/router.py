import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.schemas import PaginatedResponse
from app.core.security import Role
from app.modules.audit.router import record_audit_log
from app.modules.auth.dependencies import AuthContext, get_auth_context
from app.modules.integrations.github_client import GitHubAppService, GitHubIntegrationError
from app.modules.integrations.models import IntegrationConnection
from app.modules.integrations.router import get_github_service
from app.modules.projects.router import _resolve_project_role, get_authorized_project
from app.modules.repositories.models import Repository, RepositoryFile, RepositorySnapshot
from app.modules.repositories.schemas import (
    BranchRead,
    CommitRead,
    FileContentResponse,
    RepositoryConnectRequest,
    RepositoryFileRead,
    RepositoryRead,
    RepositorySnapshotRead,
    SnapshotCreateRequest,
)
from app.modules.repositories.workspace_service import WorkspaceError, WorkspaceService

router = APIRouter(prefix="/repositories", tags=["repositories"])

_workspace_service: WorkspaceService | None = None


def get_workspace_service() -> WorkspaceService:
    global _workspace_service
    if _workspace_service is None:
        _workspace_service = WorkspaceService()
    return _workspace_service


def _get_authorized_repository(
    db: Session,
    ctx: AuthContext,
    repo_id: uuid.UUID,
    min_role: Role = Role.VIEWER,
) -> Repository:
    repo = db.scalar(
        select(Repository).where(
            Repository.id == repo_id,
            Repository.organization_id == ctx.organization_id,
            Repository.deleted_at.is_(None),
        )
    )
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")
    get_authorized_project(db, ctx, repo.project_id, min_role)
    return repo


def _latest_snapshot(db: Session, repo_id: uuid.UUID) -> RepositorySnapshotRead | None:
    snap = db.scalar(
        select(RepositorySnapshot)
        .where(RepositorySnapshot.repository_id == repo_id)
        .order_by(RepositorySnapshot.created_at.desc())
        .limit(1)
    )
    return RepositorySnapshotRead.model_validate(snap) if snap else None


def _to_repo_read(db: Session, repo: Repository) -> RepositoryRead:
    data = RepositoryRead.model_validate(repo)
    data.latest_snapshot = _latest_snapshot(db, repo.id)
    return data


@router.get("", response_model=list[RepositoryRead])
def list_repositories(
    project_id: uuid.UUID | None = Query(default=None),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[RepositoryRead]:
    """List repositories linked to authorized projects in the active organization."""
    stmt = select(Repository).where(
        Repository.organization_id == ctx.organization_id,
        Repository.deleted_at.is_(None),
    )
    if project_id:
        get_authorized_project(db, ctx, project_id, Role.VIEWER)
        stmt = stmt.where(Repository.project_id == project_id)

    rows = db.scalars(stmt.order_by(Repository.created_at.desc())).all()
    authorized = [r for r in rows if _resolve_project_role(db, ctx, r.project_id) is not None]
    return [_to_repo_read(db, repo) for repo in authorized]


@router.post("", response_model=RepositoryRead, status_code=status.HTTP_201_CREATED)
def connect_repository(
    payload: RepositoryConnectRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    gh: GitHubAppService = Depends(get_github_service),
) -> RepositoryRead:
    """Link a GitHub repository from an organization installation to an authorized project."""
    project, _ = get_authorized_project(db, ctx, payload.project_id, Role.PROJECT_ADMIN)

    conn = db.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.id == payload.integration_connection_id,
            IntegrationConnection.organization_id == ctx.organization_id,
            IntegrationConnection.deleted_at.is_(None),
        )
    )
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integration connection not found")

    try:
        remote = gh.get_repository(conn.installation_id, payload.owner, payload.name)
    except GitHubIntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    full_name = str(remote["full_name"])
    existing = db.scalar(
        select(Repository).where(
            Repository.project_id == project.id,
            Repository.full_name == full_name,
            Repository.deleted_at.is_(None),
        )
    )
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Repository already connected to project")

    repo = Repository(
        organization_id=ctx.organization_id,
        project_id=project.id,
        integration_connection_id=conn.id,
        provider="github",
        github_repo_id=int(remote["id"]),
        owner=str(remote["owner"]["login"]),
        name=str(remote["name"]),
        full_name=full_name,
        default_branch=str(remote.get("default_branch", "main")),
        clone_url=str(remote["clone_url"]),
        is_private=bool(remote.get("private", True)),
        framework_metadata={},
    )
    db.add(repo)
    db.flush()

    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=project.id,
        actor_user_id=ctx.user.id,
        action="repository.connect",
        resource_type="repository",
        resource_id=str(repo.id),
        metadata={"full_name": repo.full_name, "default_branch": repo.default_branch},
    )
    db.commit()
    db.refresh(repo)
    return _to_repo_read(db, repo)


@router.get("/{repo_id}", response_model=RepositoryRead)
def get_repository(
    repo_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> RepositoryRead:
    repo = _get_authorized_repository(db, ctx, repo_id, Role.VIEWER)
    return _to_repo_read(db, repo)


@router.get("/{repo_id}/branches", response_model=list[BranchRead])
def list_repository_branches(
    repo_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    gh: GitHubAppService = Depends(get_github_service),
) -> list[BranchRead]:
    repo = _get_authorized_repository(db, ctx, repo_id, Role.VIEWER)
    if not repo.integration_connection_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Repository has no active integration")
    conn = db.get(IntegrationConnection, repo.integration_connection_id)
    if not conn or conn.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integration connection unavailable")

    try:
        branches = gh.list_branches(conn.installation_id, repo.owner, repo.name)
    except GitHubIntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return [
        BranchRead(
            name=str(b["name"]),
            commit_sha=str(b["commit"]["sha"]),
            protected=bool(b.get("protected", False)),
        )
        for b in branches
    ]


@router.get("/{repo_id}/commits", response_model=list[CommitRead])
def list_repository_commits(
    repo_id: uuid.UUID,
    branch: str | None = Query(default=None),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    gh: GitHubAppService = Depends(get_github_service),
) -> list[CommitRead]:
    repo = _get_authorized_repository(db, ctx, repo_id, Role.VIEWER)
    if not repo.integration_connection_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Repository has no active integration")
    conn = db.get(IntegrationConnection, repo.integration_connection_id)
    if not conn or conn.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integration connection unavailable")

    target_branch = branch or repo.default_branch
    try:
        commits = gh.list_commits(conn.installation_id, repo.owner, repo.name, target_branch)
    except GitHubIntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return [
        CommitRead(
            sha=str(c["sha"]),
            message=str(c.get("commit", {}).get("message", "")).splitlines()[0],
            author_name=str(c.get("commit", {}).get("author", {}).get("name", "unknown")),
            authored_at=c.get("commit", {}).get("author", {}).get("date"),
        )
        for c in commits
    ]


@router.post("/{repo_id}/snapshots", response_model=RepositorySnapshotRead, status_code=status.HTTP_201_CREATED)
def create_repository_snapshot(
    repo_id: uuid.UUID,
    payload: SnapshotCreateRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    gh: GitHubAppService = Depends(get_github_service),
    ws: WorkspaceService = Depends(get_workspace_service),
) -> RepositorySnapshotRead:
    """Clone the repository branch into an isolated workspace and extract source file metadata."""
    repo = _get_authorized_repository(db, ctx, repo_id, Role.DEVELOPER)
    target_branch = payload.branch or repo.default_branch

    auth_header: str | None = None
    if repo.integration_connection_id and repo.clone_url.startswith(("http://", "https://")):
        conn = db.get(IntegrationConnection, repo.integration_connection_id)
        if not conn or conn.deleted_at is not None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integration connection unavailable")
        try:
            auth_header = gh.build_git_auth_header(conn.installation_id)
        except GitHubIntegrationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    snapshot_id = uuid.uuid4()
    try:
        result = ws.clone_snapshot(
            organization_id=ctx.organization_id,
            project_id=repo.project_id,
            snapshot_id=snapshot_id,
            clone_url=repo.clone_url,
            branch=target_branch,
            auth_header=auth_header,
        )
    except WorkspaceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    now = datetime.now(UTC)
    snapshot = RepositorySnapshot(
        id=snapshot_id,
        organization_id=ctx.organization_id,
        project_id=repo.project_id,
        repository_id=repo.id,
        commit_sha=result.commit_sha,
        branch=result.branch,
        status="ready",
        workspace_path=str(result.workspace_path),
        file_count=len(result.files),
        indexed_at=now,
    )
    db.add(snapshot)
    db.flush()

    for f in result.files:
        db.add(
            RepositoryFile(
                snapshot_id=snapshot.id,
                file_path=f.file_path,
                language=f.language,
                sha256=f.sha256,
                byte_size=f.byte_size,
            )
        )

    repo.last_synced_at = now
    record_audit_log(
        db,
        organization_id=ctx.organization_id,
        project_id=repo.project_id,
        actor_user_id=ctx.user.id,
        action="repository.snapshot.create",
        resource_type="repository_snapshot",
        resource_id=str(snapshot.id),
        metadata={"branch": target_branch, "commit_sha": result.commit_sha, "file_count": len(result.files)},
    )
    db.commit()
    db.refresh(snapshot)
    return RepositorySnapshotRead.model_validate(snapshot)


@router.get("/{repo_id}/snapshots", response_model=list[RepositorySnapshotRead])
def list_repository_snapshots(
    repo_id: uuid.UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[RepositorySnapshotRead]:
    repo = _get_authorized_repository(db, ctx, repo_id, Role.VIEWER)
    rows = db.scalars(
        select(RepositorySnapshot)
        .where(RepositorySnapshot.repository_id == repo.id)
        .order_by(RepositorySnapshot.created_at.desc())
    ).all()
    return [RepositorySnapshotRead.model_validate(s) for s in rows]


@router.get("/snapshots/{snapshot_id}/files", response_model=PaginatedResponse[RepositoryFileRead])
def list_snapshot_files(
    snapshot_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> PaginatedResponse[RepositoryFileRead]:
    snapshot = db.scalar(
        select(RepositorySnapshot).where(
            RepositorySnapshot.id == snapshot_id,
            RepositorySnapshot.organization_id == ctx.organization_id,
        )
    )
    if not snapshot:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Snapshot not found")
    get_authorized_project(db, ctx, snapshot.project_id, Role.VIEWER)

    filters = [RepositoryFile.snapshot_id == snapshot.id]
    if search:
        filters.append(RepositoryFile.file_path.ilike(f"%{search}%"))

    total = db.scalar(select(func.count()).select_from(RepositoryFile).where(*filters)) or 0
    rows = db.scalars(
        select(RepositoryFile).where(*filters).order_by(RepositoryFile.file_path.asc()).offset(offset).limit(limit)
    ).all()
    return PaginatedResponse(
        items=[RepositoryFileRead.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/snapshots/{snapshot_id}/file-content", response_model=FileContentResponse)
def read_snapshot_file_content(
    snapshot_id: uuid.UUID,
    path: str = Query(min_length=1),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    ws: WorkspaceService = Depends(get_workspace_service),
) -> FileContentResponse:
    snapshot = db.scalar(
        select(RepositorySnapshot).where(
            RepositorySnapshot.id == snapshot_id,
            RepositorySnapshot.organization_id == ctx.organization_id,
        )
    )
    if not snapshot or not snapshot.workspace_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Snapshot workspace not available")
    get_authorized_project(db, ctx, snapshot.project_id, Role.VIEWER)

    try:
        content = ws.read_workspace_file(snapshot.workspace_path, path)
    except WorkspaceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return FileContentResponse(snapshot_id=snapshot.id, file_path=path, content=content)
