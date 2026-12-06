import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SuiteExecutionResult:
    suite_type: str
    status: str  # passed | failed | skipped_not_configured
    duration_ms: int
    summary: dict[str, Any]
    log_output: str


def _scrubbed_env() -> dict[str, str]:
    allowed = ("PATH", "SystemRoot", "TEMP", "TMP", "HOME", "USERPROFILE", "NODE_PATH")
    return {k: os.environ[k] for k in allowed if k in os.environ}


def audit_jsx_accessibility(repo_dir: Path, file_paths: list[str]) -> SuiteExecutionResult:
    """Run static semantic HTML & ARIA accessibility checks on modified frontend files."""
    start = time.perf_counter()
    issues: list[dict[str, str]] = []
    checked_files: list[str] = []

    for rel in file_paths:
        if not rel.endswith((".tsx", ".jsx", ".html")):
            continue
        target = (repo_dir / rel).resolve()
        if not target.is_relative_to(repo_dir.resolve()) or not target.is_file():
            continue
        checked_files.append(rel)
        text = target.read_text(encoding="utf-8", errors="replace")

        for match in re.finditer(r"<img\b([^>]*)>", text):
            if "alt=" not in match.group(1):
                issues.append({"file": rel, "rule": "img-alt", "message": "<img> missing alt attribute"})

        for match in re.finditer(r"<(div|span)\b([^>]*onClick[^>]*)>", text):
            attrs = match.group(2)
            if "role=" not in attrs and "tabIndex" not in attrs:
                issues.append(
                    {
                        "file": rel,
                        "rule": "interactive-element-keyboard",
                        "message": f"Clickable <{match.group(1)}> missing role/keyboard support",
                    }
                )

        if re.search(r'aria-label\s*=\s*["\']\s*["\']', text):
            issues.append(
                {"file": rel, "rule": "aria-label-nonempty", "message": "Empty aria-label attribute detected"}
            )

    duration_ms = int((time.perf_counter() - start) * 1000)
    status = "failed" if issues else "passed"
    log = f"Checked {len(checked_files)} modified UI file(s).\n" + (
        "\n".join(f"[{i['rule']}] {i['file']}: {i['message']}" for i in issues)
        if issues
        else "0 accessibility issues found."
    )
    return SuiteExecutionResult(
        suite_type="accessibility",
        status=status,
        duration_ms=duration_ms,
        summary={"checked_files": checked_files, "issues": issues, "issue_count": len(issues)},
        log_output=log,
    )


class TestingEngine:
    """Executes real code, unit, browser, Storybook, and accessibility validation suites."""

    def _run_npm_script(
        self,
        *,
        repo_dir: Path,
        suite_type: str,
        script_name: str,
        scripts: dict[str, str],
        has_node_modules: bool,
    ) -> SuiteExecutionResult:
        if script_name not in scripts:
            return SuiteExecutionResult(
                suite_type=suite_type,
                status="skipped_not_configured",
                duration_ms=0,
                summary={"reason": f"No '{script_name}' script defined in package.json"},
                log_output=f"Skipped {suite_type}: script '{script_name}' is not configured in package.json.",
            )
        if not has_node_modules:
            return SuiteExecutionResult(
                suite_type=suite_type,
                status="skipped_not_configured",
                duration_ms=0,
                summary={"reason": "node_modules is not installed in snapshot workspace"},
                log_output=f"Skipped {suite_type}: dependencies are not installed in isolated workspace.",
            )

        npm_bin = "npm.cmd" if os.name == "nt" else "npm"
        start = time.perf_counter()
        proc = subprocess.run(
            [npm_bin, "run", script_name],
            cwd=str(repo_dir),
            env=_scrubbed_env(),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        duration_ms = int((time.perf_counter() - start) * 1000)
        combined = f"{proc.stdout}\n{proc.stderr}".strip()
        return SuiteExecutionResult(
            suite_type=suite_type,
            status="passed" if proc.returncode == 0 else "failed",
            duration_ms=duration_ms,
            summary={"script": script_name, "exit_code": proc.returncode},
            log_output=combined[-8000:] if combined else f"Exit code {proc.returncode}",
        )

    def run_all(self, repo_dir: Path, modified_files: list[str]) -> list[SuiteExecutionResult]:
        pkg_path = repo_dir / "package.json"
        scripts: dict[str, str] = {}
        if pkg_path.is_file():
            try:
                pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
                scripts = dict(pkg.get("scripts") or {})
            except Exception:
                scripts = {}

        has_node_modules = (repo_dir / "node_modules").is_dir()

        results = [
            self._run_npm_script(
                repo_dir=repo_dir,
                suite_type="typecheck",
                script_name="typecheck",
                scripts=scripts,
                has_node_modules=has_node_modules,
            ),
            self._run_npm_script(
                repo_dir=repo_dir,
                suite_type="lint",
                script_name="lint",
                scripts=scripts,
                has_node_modules=has_node_modules,
            ),
            self._run_npm_script(
                repo_dir=repo_dir,
                suite_type="build",
                script_name="build",
                scripts=scripts,
                has_node_modules=has_node_modules,
            ),
            self._run_npm_script(
                repo_dir=repo_dir,
                suite_type="unit_tests",
                script_name="test",
                scripts=scripts,
                has_node_modules=has_node_modules,
            ),
            self._run_npm_script(
                repo_dir=repo_dir,
                suite_type="playwright",
                script_name="test:e2e",
                scripts=scripts,
                has_node_modules=has_node_modules,
            ),
            self._run_npm_script(
                repo_dir=repo_dir,
                suite_type="storybook",
                script_name="build-storybook",
                scripts=scripts,
                has_node_modules=has_node_modules,
            ),
            audit_jsx_accessibility(repo_dir, modified_files),
        ]
        return results
