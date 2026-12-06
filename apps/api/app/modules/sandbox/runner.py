import json
import os
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings
from app.modules.projects.models import ProjectPolicy
from app.modules.security_gate.policy_enforcer import GitTreeInspectionResult, inspect_workspace_changes


class SandboxExecutionError(Exception):
    """Raised when isolated sandbox execution fails."""


@dataclass(frozen=True)
class TransformedFilePatch:
    file_path: str
    change_type: str
    additions: int
    deletions: int
    original_content: str
    modified_content: str
    unified_diff: str


@dataclass(frozen=True)
class SandboxTransformResult:
    isolation_mode: str
    sandbox_repo_path: Path
    branch_name: str
    commit_sha: str | None
    policy_check: GitTreeInspectionResult
    file_patches: list[TransformedFilePatch]
    full_diff: str
    logs: str


def _default_transformer_cli_path() -> Path:
    return Path(__file__).resolve().parents[5] / "packages" / "code-transformer" / "dist" / "cli.js"


def _scrubbed_sandbox_env() -> dict[str, str]:
    """Build a minimal environment for sandbox execution without control-plane secrets."""
    allowed_keys = ("PATH", "SystemRoot", "TEMP", "TMP", "HOME", "USERPROFILE", "NODE_PATH")
    return {k: os.environ[k] for k in allowed_keys if k in os.environ}


def _docker_available() -> bool:
    try:
        proc = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, timeout=3, check=False
        )
        return proc.returncode == 0
    except Exception:
        return False


class SandboxRunner:
    """
    Executes untrusted AST transformations inside a disposable copy of the snapshot workspace.
    Enforces scrubbed environments, resource limits, and the Frontend-Only Policy Gate.
    """

    def __init__(self, *, workspace_root: str | Path | None = None, transformer_cli: Path | None = None) -> None:
        settings = get_settings()
        self._root = Path(workspace_root or settings.workspace_root).resolve()
        self._cli_path = transformer_cli or _default_transformer_cli_path()

    def resolve_isolation_mode(self) -> str:
        mode = get_settings().sandbox_mode
        if mode in {"docker", "gvisor", "local_isolated"}:
            return mode
        if _docker_available():
            return "docker"
        return "local_isolated"

    def _run_git(self, args: list[str], cwd: Path) -> str:
        proc = subprocess.run(
            ["git", "-c", "core.longpaths=true", *args],
            cwd=str(cwd),
            env=_scrubbed_sandbox_env(),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode != 0:
            raise SandboxExecutionError(f"Git error in sandbox: {proc.stderr.strip()}")
        return proc.stdout

    def execute_transformation(
        self,
        *,
        source_snapshot_dir: Path,
        cycle_id: uuid.UUID,
        change_request_id: uuid.UUID,
        operations: list[dict],
        policy: ProjectPolicy | None,
    ) -> SandboxTransformResult:
        if not self._cli_path.is_file():
            raise SandboxExecutionError(
                f"Code transformer CLI missing at {self._cli_path}. Run `npm run build` in packages/code-transformer."
            )

        sandbox_repo = self._root / "sandboxes" / str(change_request_id) / str(cycle_id) / "repo"
        if sandbox_repo.exists():
            shutil.rmtree(sandbox_repo)
        sandbox_repo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source_snapshot_dir, sandbox_repo)

        branch_name = f"eftp/cr-{str(change_request_id)[:8]}-c-{str(cycle_id)[:4]}"
        self._run_git(["checkout", "-b", branch_name], cwd=sandbox_repo)

        ops_file = sandbox_repo.parent / "operations.json"
        ops_file.write_text(json.dumps(operations), encoding="utf-8")

        isolation_mode = self.resolve_isolation_mode()
        timeout = get_settings().sandbox_timeout_seconds

        if isolation_mode in {"docker", "gvisor"}:
            docker_cmd = [
                "docker",
                "run",
                "--rm",
                "--cpus=1",
                "--memory=1g",
                "--pids-limit=128",
                "--network=none",
                "-v",
                f"{sandbox_repo}:/workspace",
                "-v",
                f"{ops_file}:/ops.json:ro",
                "-v",
                f"{self._cli_path.parent.parent}:/transformer:ro",
                "node:22-alpine",
                "node",
                "/transformer/dist/cli.js",
                "/workspace",
                "/ops.json",
            ]
            if isolation_mode == "gvisor":
                docker_cmd.insert(3, "--runtime=runsc")
            proc = subprocess.run(docker_cmd, capture_output=True, text=True, timeout=timeout, check=False)
        else:
            proc = subprocess.run(
                ["node", str(self._cli_path), str(sandbox_repo), str(ops_file)],
                cwd=str(sandbox_repo),
                env=_scrubbed_sandbox_env(),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )

        logs = f"[isolation={isolation_mode}]\n{proc.stdout}\n{proc.stderr}".strip()
        if proc.returncode != 0:
            raise SandboxExecutionError(f"Sandbox transformer failed ({proc.returncode}): {proc.stderr.strip()}")

        # CRITICAL: Always enforce Frontend-Only Security Gate on the actual resulting Git tree!
        policy_check = inspect_workspace_changes(sandbox_repo, policy)
        if not policy_check.passed:
            # Revert all unauthorized changes immediately; never commit or deliver
            self._run_git(["reset", "--hard", "HEAD"], cwd=sandbox_repo)
            self._run_git(["clean", "-fd"], cwd=sandbox_repo)
            return SandboxTransformResult(
                isolation_mode=isolation_mode,
                sandbox_repo_path=sandbox_repo,
                branch_name=branch_name,
                commit_sha=None,
                policy_check=policy_check,
                file_patches=[],
                full_diff="",
                logs=logs,
            )

        # Stage authorized changes and inspect diff vs HEAD
        self._run_git(["add", "-A"], cwd=sandbox_repo)
        full_diff = self._run_git(["diff", "--cached"], cwd=sandbox_repo)
        numstat_raw = self._run_git(["diff", "--cached", "--numstat"], cwd=sandbox_repo)

        numstats: dict[str, tuple[int, int]] = {}
        for line in numstat_raw.splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                adds = int(parts[0]) if parts[0].isdigit() else 0
                dels = int(parts[1]) if parts[1].isdigit() else 0
                numstats[parts[2]] = (adds, dels)

        file_patches: list[TransformedFilePatch] = []
        seen_paths: set[str] = set()
        for change_type, rel_path in policy_check.changed_entries:
            if rel_path in seen_paths:
                continue
            seen_paths.add(rel_path)

            orig_proc = subprocess.run(
                ["git", "show", f"HEAD:{rel_path}"],
                cwd=str(sandbox_repo),
                capture_output=True,
                text=True,
                check=False,
            )
            original_content = orig_proc.stdout if orig_proc.returncode == 0 else ""

            mod_file = (sandbox_repo / rel_path).resolve()
            modified_content = mod_file.read_text(encoding="utf-8", errors="replace") if mod_file.is_file() else ""
            file_diff = self._run_git(["diff", "--cached", "--", rel_path], cwd=sandbox_repo)
            adds, dels = numstats.get(rel_path, (0, 0))

            file_patches.append(
                TransformedFilePatch(
                    file_path=rel_path,
                    change_type=change_type,
                    additions=adds,
                    deletions=dels,
                    original_content=original_content,
                    modified_content=modified_content,
                    unified_diff=file_diff,
                )
            )

        commit_sha: str | None = None
        if file_patches:
            self._run_git(["config", "user.name", "EFTP Sandbox Bot"], cwd=sandbox_repo)
            self._run_git(["config", "user.email", "sandbox@eftp.local"], cwd=sandbox_repo)
            self._run_git(["commit", "-m", f"feat(eftp): apply cycle {cycle_id} transformation"], cwd=sandbox_repo)
            commit_sha = self._run_git(["rev-parse", "HEAD"], cwd=sandbox_repo).strip()

        return SandboxTransformResult(
            isolation_mode=isolation_mode,
            sandbox_repo_path=sandbox_repo,
            branch_name=branch_name,
            commit_sha=commit_sha,
            policy_check=policy_check,
            file_patches=file_patches,
            full_diff=full_diff,
            logs=logs,
        )
