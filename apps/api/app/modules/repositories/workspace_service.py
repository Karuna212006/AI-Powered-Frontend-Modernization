import hashlib
import os
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings

EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "jsx",
    ".css": "css",
    ".scss": "scss",
    ".html": "html",
    ".json": "json",
    ".md": "markdown",
    ".py": "python",
    ".yml": "yaml",
    ".yaml": "yaml",
}

IGNORED_PREFIXES = ("node_modules/", ".git/", "dist/", "build/", ".venv/")
MAX_INDEXED_FILE_BYTES = 1_000_000


class WorkspaceError(Exception):
    """Raised when isolated Git workspace operations fail."""


@dataclass(frozen=True)
class IndexedFileRecord:
    file_path: str
    language: str | None
    sha256: str
    byte_size: int


@dataclass(frozen=True)
class CloneResult:
    workspace_path: Path
    commit_sha: str
    branch: str
    files: list[IndexedFileRecord]


class WorkspaceService:
    """Manages isolated Git repository workspaces with zero persisted credentials."""

    def __init__(self, workspace_root: str | Path | None = None) -> None:
        root = workspace_root or get_settings().workspace_root
        self._root = Path(root).resolve()

    def _run_git(self, args: list[str], *, cwd: Path | None = None, extra_header: str | None = None) -> str:
        cmd = ["git", "-c", "core.longpaths=true"]
        if extra_header:
            cmd.extend(["-c", f"http.extraheader={extra_header}"])
        cmd.extend(args)

        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if proc.returncode != 0:
            # Redact any potential header token before raising
            stderr = proc.stderr.strip()
            if extra_header:
                stderr = stderr.replace(extra_header, "[REDACTED]")
            raise WorkspaceError(f"Git command failed ({proc.returncode}): {stderr}")
        return proc.stdout.strip()

    def clone_snapshot(
        self,
        *,
        organization_id: uuid.UUID,
        project_id: uuid.UUID,
        snapshot_id: uuid.UUID,
        clone_url: str,
        branch: str,
        auth_header: str | None = None,
    ) -> CloneResult:
        """Clone repository branch into an isolated workspace and index tracked source files."""
        target_dir = self._root / str(organization_id) / str(project_id) / str(snapshot_id) / "repo"
        target_dir.parent.mkdir(parents=True, exist_ok=True)
        if target_dir.exists():
            shutil.rmtree(target_dir)

        self._run_git(
            ["clone", "--depth", "1", "--branch", branch, clone_url, str(target_dir)],
            extra_header=auth_header,
        )
        commit_sha = self._run_git(["rev-parse", "HEAD"], cwd=target_dir)
        files = self.extract_file_inventory(target_dir)
        return CloneResult(workspace_path=target_dir, commit_sha=commit_sha, branch=branch, files=files)

    def extract_file_inventory(self, repo_dir: Path) -> list[IndexedFileRecord]:
        """List tracked files inside the repository workspace with SHA-256 hashes."""
        raw_paths = self._run_git(["ls-files"], cwd=repo_dir)
        records: list[IndexedFileRecord] = []
        repo_resolved = repo_dir.resolve()

        for line in raw_paths.splitlines():
            rel_path = line.strip().replace("\\", "/")
            if not rel_path or rel_path.startswith(IGNORED_PREFIXES):
                continue
            full_path = (repo_resolved / rel_path).resolve()
            if not full_path.is_relative_to(repo_resolved) or not full_path.is_file():
                continue

            size = full_path.stat().st_size
            if size > MAX_INDEXED_FILE_BYTES:
                continue

            digest = hashlib.sha256(full_path.read_bytes()).hexdigest()
            ext = full_path.suffix.lower()
            records.append(
                IndexedFileRecord(
                    file_path=rel_path,
                    language=EXTENSION_LANGUAGE_MAP.get(ext),
                    sha256=digest,
                    byte_size=size,
                )
            )
        return records

    def read_workspace_file(self, workspace_path: str | Path, file_path: str) -> str:
        """Safely read a source file inside an isolated snapshot workspace."""
        root = Path(workspace_path).resolve()
        candidate = (root / file_path).resolve()
        if not candidate.is_relative_to(root):
            raise WorkspaceError("Path traversal attempt rejected")
        if not candidate.is_file():
            raise WorkspaceError("File not found in workspace")
        return candidate.read_text(encoding="utf-8", errors="replace")

    def create_branch(self, workspace_path: str | Path, branch_name: str) -> str:
        repo_dir = Path(workspace_path).resolve()
        self._run_git(["checkout", "-b", branch_name], cwd=repo_dir)
        return self._run_git(["rev-parse", "HEAD"], cwd=repo_dir)

    def commit_changes(
        self,
        workspace_path: str | Path,
        *,
        message: str,
        author_name: str = "EFTP Platform Bot",
        author_email: str = "bot@eftp.local",
    ) -> str:
        repo_dir = Path(workspace_path).resolve()
        self._run_git(["config", "user.name", author_name], cwd=repo_dir)
        self._run_git(["config", "user.email", author_email], cwd=repo_dir)
        self._run_git(["add", "-A"], cwd=repo_dir)
        self._run_git(["commit", "-m", message], cwd=repo_dir)
        return self._run_git(["rev-parse", "HEAD"], cwd=repo_dir)

    def get_diff(self, workspace_path: str | Path, base_ref: str = "HEAD~1", head_ref: str = "HEAD") -> str:
        repo_dir = Path(workspace_path).resolve()
        return self._run_git(["diff", base_ref, head_ref], cwd=repo_dir)

    def push_branch(
        self,
        workspace_path: str | Path,
        branch_name: str,
        *,
        auth_header: str | None = None,
    ) -> None:
        repo_dir = Path(workspace_path).resolve()
        self._run_git(
            ["push", "-u", "origin", branch_name],
            cwd=repo_dir,
            extra_header=auth_header,
        )
