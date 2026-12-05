import json
import subprocess
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from pydantic import BaseModel


class PropSchemaItem(BaseModel):
    name: str
    type: str
    required: bool


class DiscoveredComponentItem(BaseModel):
    name: str
    filePath: str
    framework: str
    exportType: str
    category: str
    propsTypeName: str | None = None
    props: list[PropSchemaItem] = []
    hooks: list[str] = []
    imports: list[str] = []
    styles: list[str] = []
    jsxUsages: list[str] = []
    testFiles: list[str] = []


class DependencyEdgeItem(BaseModel):
    sourceName: str
    sourceFilePath: str
    targetName: str
    targetFilePath: str
    dependencyType: str


class DesignTokenItem(BaseModel):
    tokenName: str
    category: str
    value: str
    sourcePath: str


class FrameworkDetection(BaseModel):
    adapter: str
    framework: str
    reactVersion: str | None = None
    typescriptVersion: str | None = None
    buildSystem: str | None = None
    packageManager: str = "npm"
    cssFrameworks: list[str] = []
    componentLibraries: list[str] = []
    testingFrameworks: list[str] = []


class RepositoryAnalysisOutput(BaseModel):
    framework: FrameworkDetection
    components: list[DiscoveredComponentItem]
    dependencies: list[DependencyEdgeItem]
    designTokens: list[DesignTokenItem]


class RepoAnalysisError(Exception):
    """Raised when AST repository analysis fails."""


class FrameworkAdapter(ABC):
    """Abstract framework adapter enabling multi-framework repository intelligence."""

    name: str

    @abstractmethod
    def supports(self, repo_root: Path) -> bool:
        """Return True if this adapter supports the repository at repo_root."""

    @abstractmethod
    def analyze(self, repo_root: Path) -> RepositoryAnalysisOutput:
        """Analyze repository structure, components, props, dependencies, and tokens."""


def _default_analyzer_cli_path() -> Path:
    # Resolves <monorepo-root>/packages/repo-analyzer/dist/cli.js
    return Path(__file__).resolve().parents[5] / "packages" / "repo-analyzer" / "dist" / "cli.js"


class ReactTypeScriptViteAdapter(FrameworkAdapter):
    """Framework adapter for React + TypeScript + Vite/SPA repositories using ts-morph AST."""

    name = "ReactTypeScriptViteAdapter"

    def __init__(self, cli_path: Path | None = None) -> None:
        self._cli_path = cli_path or _default_analyzer_cli_path()

    def supports(self, repo_root: Path) -> bool:
        pkg_path = repo_root / "package.json"
        if not pkg_path.is_file():
            return False
        try:
            data: dict[str, Any] = json.loads(pkg_path.read_text(encoding="utf-8"))
        except Exception:
            return False
        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        return "react" in deps or any(repo_root.glob("src/**/*.tsx"))

    def analyze(self, repo_root: Path) -> RepositoryAnalysisOutput:
        if not self._cli_path.is_file():
            raise RepoAnalysisError(
                f"AST analyzer bundle not built at {self._cli_path}. Run `npm run build` in packages/repo-analyzer."
            )
        proc = subprocess.run(
            ["node", str(self._cli_path), str(repo_root.resolve())],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if proc.returncode != 0:
            raise RepoAnalysisError(f"AST analyzer failed ({proc.returncode}): {proc.stderr.strip()}")
        try:
            raw = json.loads(proc.stdout)
            return RepositoryAnalysisOutput.model_validate(raw)
        except Exception as exc:
            raise RepoAnalysisError(f"Invalid AST analyzer output: {exc}") from exc


class FrameworkAdapterRegistry:
    """Registry selecting the appropriate framework adapter for a repository workspace."""

    def __init__(self, adapters: list[FrameworkAdapter] | None = None) -> None:
        self._adapters = adapters or [ReactTypeScriptViteAdapter()]

    def select_adapter(self, repo_root: Path) -> FrameworkAdapter:
        for adapter in self._adapters:
            if adapter.supports(repo_root):
                return adapter
        # Fallback to initial React/TS adapter for unconfigured/minimal TS repos
        return self._adapters[0]
