import os
import subprocess
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

from app.modules.projects.models import ProjectPolicy

ALWAYS_FORBIDDEN_FILENAMES = {
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "pnpm-workspace.yaml",
    "yarn.lock",
    "bun.lock",
    "bun.lockb",
    "tsconfig.json",
    "tsconfig.app.json",
    "tsconfig.node.json",
    "vite.config.ts",
    "vite.config.js",
    "webpack.config.js",
    "next.config.js",
    "next.config.mjs",
    ".gitlab-ci.yml",
    "dockerfile",
    "docker-compose.yml",
}


@dataclass(frozen=True)
class PolicyViolation:
    event_type: str
    severity: str
    violated_path: str
    reason: str


@dataclass(frozen=True)
class GitTreeInspectionResult:
    passed: bool
    changed_entries: list[tuple[str, str]]  # (status_code, file_path)
    violations: list[PolicyViolation]


def _is_forbidden_manifest_or_config(norm_path: str) -> str | None:
    lower = norm_path.lower()
    basename = PurePosixPath(lower).name
    if basename in ALWAYS_FORBIDDEN_FILENAMES:
        return f"Protected manifest, lockfile, or build config cannot be modified: {norm_path}"
    if basename.startswith(".env") or basename.endswith((".pem", ".key")):
        return f"Secret or environment file modification blocked: {norm_path}"
    if lower.startswith(".github/"):
        return f"CI/workflow file modification blocked: {norm_path}"
    return None


def inspect_workspace_changes(repo_dir: Path, policy: ProjectPolicy | None) -> GitTreeInspectionResult:
    """
    Validate the actual Git working tree and diff against frontend-only ProjectPolicy.
    Never trusts the AI agent; checks additions, modifications, deletions, renames,
    symlinks, path traversal, manifests, lockfiles, build configs, and workflows.
    """
    if not policy:
        return GitTreeInspectionResult(
            passed=False,
            changed_entries=[],
            violations=[
                PolicyViolation(
                    event_type="policy.missing",
                    severity="critical",
                    violated_path="*",
                    reason="ProjectPolicy is missing; refusing transformation delivery",
                )
            ],
        )

    resolved_root = repo_dir.resolve()
    violations: list[PolicyViolation] = []
    changed_entries: list[tuple[str, str]] = []

    # 1. Scan resulting directory tree for symlinks (excluding .git and node_modules)
    for current_root, dirs, files in os.walk(resolved_root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in {".git", "node_modules"}]
        for name in [*dirs, *files]:
            candidate = Path(current_root) / name
            if candidate.is_symlink():
                rel = candidate.relative_to(resolved_root).as_posix()
                violations.append(
                    PolicyViolation(
                        event_type="security.symlink_detected",
                        severity="critical",
                        violated_path=rel,
                        reason=f"Symlink detected inside workspace: {rel}",
                    )
                )

    # 2. Inspect git status --porcelain (covers staged/unstaged/untracked/deleted/renamed)
    proc = subprocess.run(
        ["git", "-c", "core.longpaths=true", "status", "--porcelain=v1", "-uall"],
        cwd=str(resolved_root),
        capture_output=True,
        text=True,
        check=True,
    )

    perms = policy.permissions or {}
    allow_create = bool(perms.get("create_components", True))
    allow_modify = bool(perms.get("modify_components", True))
    allow_delete = bool(perms.get("delete_components", False))

    for raw_line in proc.stdout.splitlines():
        if len(raw_line) < 4:
            continue
        code = raw_line[:2].strip()
        path_part = raw_line[3:].strip()

        paths_to_check: list[str] = []
        if " -> " in path_part:
            old_p, new_p = path_part.split(" -> ", 1)
            paths_to_check = [old_p.strip('"'), new_p.strip('"')]
            change_kind = "renamed"
        else:
            paths_to_check = [path_part.strip('"')]
            if code in {"??", "A"}:
                change_kind = "created"
            elif "D" in code:
                change_kind = "deleted"
            else:
                change_kind = "modified"

        for p in paths_to_check:
            norm = p.replace("\\", "/")
            while norm.startswith("./"):
                norm = norm[2:]
            changed_entries.append((change_kind, norm))

            if ".." in PurePosixPath(norm).parts or norm.startswith("/"):
                violations.append(
                    PolicyViolation(
                        event_type="security.path_traversal",
                        severity="critical",
                        violated_path=norm,
                        reason=f"Path traversal blocked: {norm}",
                    )
                )
                continue

            # Check symlink git mode (120000)
            ls_proc = subprocess.run(
                ["git", "ls-files", "-s", "--", norm],
                cwd=str(resolved_root),
                capture_output=True,
                text=True,
                check=False,
            )
            if ls_proc.stdout.startswith("120000 "):
                violations.append(
                    PolicyViolation(
                        event_type="security.symlink_git_mode",
                        severity="critical",
                        violated_path=norm,
                        reason=f"Git symlink entry blocked: {norm}",
                    )
                )
                continue

            forbidden_reason = _is_forbidden_manifest_or_config(norm)
            if forbidden_reason:
                violations.append(
                    PolicyViolation(
                        event_type="security.protected_file_violation",
                        severity="critical",
                        violated_path=norm,
                        reason=forbidden_reason,
                    )
                )
                continue

            restricted_paths = policy.restricted_paths or []
            allowed_paths = policy.allowed_paths or []

            if any(fnmatch(norm, pat) for pat in restricted_paths):
                violations.append(
                    PolicyViolation(
                        event_type="security.restricted_path_violation",
                        severity="critical",
                        violated_path=norm,
                        reason=f"Modification touches restricted path: {norm}",
                    )
                )
                continue

            if not any(fnmatch(norm, pat) for pat in allowed_paths):
                violations.append(
                    PolicyViolation(
                        event_type="security.unallowed_path_violation",
                        severity="high",
                        violated_path=norm,
                        reason=f"Path is outside project allowed_paths: {norm}",
                    )
                )
                continue

            if change_kind == "created" and not allow_create:
                violations.append(
                    PolicyViolation(
                        event_type="security.create_disallowed",
                        severity="high",
                        violated_path=norm,
                        reason=f"Creating new components is disabled by policy: {norm}",
                    )
                )
            elif change_kind == "modified" and not allow_modify:
                violations.append(
                    PolicyViolation(
                        event_type="security.modify_disallowed",
                        severity="high",
                        violated_path=norm,
                        reason=f"Modifying components is disabled by policy: {norm}",
                    )
                )
            elif change_kind == "deleted" and not allow_delete:
                violations.append(
                    PolicyViolation(
                        event_type="security.delete_disallowed",
                        severity="high",
                        violated_path=norm,
                        reason=f"Deleting components is disabled by policy: {norm}",
                    )
                )

    return GitTreeInspectionResult(
        passed=len(violations) == 0,
        changed_entries=changed_entries,
        violations=violations,
    )
