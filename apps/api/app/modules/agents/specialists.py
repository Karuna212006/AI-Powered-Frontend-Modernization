from enum import StrEnum
from fnmatch import fnmatch
from pathlib import PurePosixPath
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.mcp.gateway import MCPServerModule
from app.modules.projects.models import ProjectPolicy
from app.modules.requirements.impact_analyzer import ImpactAnalysisResult
from app.modules.requirements.requirement_engine import StructuredRequirementSpec


class AgentId(StrEnum):
    REPO_ANALYSIS = "RepositoryAnalysisAgent"
    REQUIREMENT_UNDERSTANDING = "RequirementUnderstandingAgent"
    IMPACT_ANALYSIS = "ImpactAnalysisAgent"
    TRANSFORMATION_PLANNING = "TransformationPlanningAgent"
    CODE_TRANSFORMATION = "CodeTransformationAgent"
    TESTING = "TestingAgent"
    VISUAL_VALIDATION = "VisualValidationAgent"
    REVIEW_REPORTING = "ReviewAndReportingAgent"


class AgentDefinition(BaseModel):
    id: AgentId
    role: str
    description: str
    can_write_sandbox: bool
    allowed_mcp_tools: list[str]
    implemented_phase: str


SPECIALIZED_AGENTS: list[AgentDefinition] = [
    AgentDefinition(
        id=AgentId.REPO_ANALYSIS,
        role="Repository Analysis Agent",
        description="Analyzes repository structure, framework stack, components, props, and dependencies.",
        can_write_sandbox=False,
        allowed_mcp_tools=[
            f"{MCPServerModule.REPO_ANALYSIS}.{t}"
            for t in (
                "detect_framework",
                "list_components",
                "get_component",
                "get_props",
                "find_usages",
                "get_dependencies",
                "find_tests",
                "get_design_tokens",
            )
        ],
        implemented_phase="Phase 3–5",
    ),
    AgentDefinition(
        id=AgentId.REQUIREMENT_UNDERSTANDING,
        role="Requirement Understanding Agent",
        description=(
            "Parses natural-language requirements and Figma specs into validated specifications "
            "and detects ambiguities."
        ),
        can_write_sandbox=False,
        allowed_mcp_tools=[
            f"{MCPServerModule.FIGMA}.{t}"
            for t in ("get_file", "get_node", "get_children", "get_styles", "get_variables", "get_screenshot")
        ],
        implemented_phase="Phase 4–5",
    ),
    AgentDefinition(
        id=AgentId.IMPACT_ANALYSIS,
        role="Impact Analysis Agent",
        description=(
            "Traverses component dependency graphs to identify affected consumers, tests, and regression risks."
        ),
        can_write_sandbox=False,
        allowed_mcp_tools=[
            f"{MCPServerModule.REPO_ANALYSIS}.find_usages",
            f"{MCPServerModule.REPO_ANALYSIS}.get_dependencies",
            f"{MCPServerModule.REPO_ANALYSIS}.find_tests",
        ],
        implemented_phase="Phase 4–5",
    ),
    AgentDefinition(
        id=AgentId.TRANSFORMATION_PLANNING,
        role="Transformation Planning Agent",
        description="Generates an ordered, policy-validated AST/component modification plan.",
        can_write_sandbox=False,
        allowed_mcp_tools=[
            f"{MCPServerModule.REPO_ANALYSIS}.get_component",
            f"{MCPServerModule.TRANSFORMATION}.validate_paths",
        ],
        implemented_phase="Phase 5",
    ),
    AgentDefinition(
        id=AgentId.CODE_TRANSFORMATION,
        role="Code Transformation Agent",
        description="Applies bounded AST modifications inside authorized frontend paths in an isolated sandbox.",
        can_write_sandbox=True,
        allowed_mcp_tools=[
            f"{MCPServerModule.TRANSFORMATION}.{t}"
            for t in (
                "create_workspace",
                "modify_component",
                "create_component",
                "run_codemod",
                "validate_paths",
                "get_diff",
                "restore_snapshot",
            )
        ],
        implemented_phase="Phase 6",
    ),
    AgentDefinition(
        id=AgentId.TESTING,
        role="Testing Agent",
        description="Runs tsc, ESLint, build, Vitest, Playwright, Storybook, and accessibility checks.",
        can_write_sandbox=False,
        allowed_mcp_tools=[
            f"{MCPServerModule.TESTING}.{t}"
            for t in (
                "run_typecheck",
                "run_lint",
                "run_build",
                "run_unit_tests",
                "run_playwright",
                "run_storybook",
                "run_accessibility",
                "capture_screenshot",
            )
        ],
        implemented_phase="Phase 7",
    ),
    AgentDefinition(
        id=AgentId.VISUAL_VALIDATION,
        role="Visual Validation Agent",
        description="Captures baseline and modified screenshots and evaluates visual and layout diffs.",
        can_write_sandbox=False,
        allowed_mcp_tools=[
            f"{MCPServerModule.REVIEW}.get_original_preview",
            f"{MCPServerModule.REVIEW}.get_modified_preview",
            f"{MCPServerModule.REVIEW}.compare_screenshots",
        ],
        implemented_phase="Phase 7",
    ),
    AgentDefinition(
        id=AgentId.REVIEW_REPORTING,
        role="Review and Reporting Agent",
        description="Synthesizes validation evidence, risk summaries, and PR descriptions for human review.",
        can_write_sandbox=False,
        allowed_mcp_tools=[
            f"{MCPServerModule.REVIEW}.generate_summary",
            f"{MCPServerModule.REVIEW}.get_validation_report",
            f"{MCPServerModule.REVIEW}.generate_pr_description",
        ],
        implemented_phase="Phase 8",
    ),
]


class PlannedStep(BaseModel):
    step_order: int
    action: Literal["modify_component", "create_component", "update_styles", "update_tests"]
    target_component: str
    target_file_path: str
    rationale: str
    preserve_invariants: list[str] = Field(default_factory=list)


class TransformationPlanSpec(BaseModel):
    objective: str
    strategy: Literal["ast_codemod_first", "hybrid_ast_and_llm"] = "ast_codemod_first"
    steps: list[PlannedStep]
    verification_checks: list[str]
    policy_validated: bool = False
    policy_violations: list[str] = Field(default_factory=list)


def validate_paths_against_policy(paths: list[str], policy: ProjectPolicy | None) -> tuple[bool, list[str]]:
    """Enforce frontend-only project path policy on planned or modified file paths."""
    if not policy:
        return False, ["Project policy is missing; cannot validate paths"]

    violations: list[str] = []
    for raw in paths:
        norm = raw.replace("\\", "/")
        while norm.startswith("./"):
            norm = norm[2:]
        if ".." in PurePosixPath(norm).parts or norm.startswith("/"):
            violations.append(f"Path traversal or absolute path blocked: {raw}")
            continue
        if any(fnmatch(norm, pat) for pat in policy.restricted_paths):
            violations.append(f"Path matches restricted pattern: {norm}")
            continue
        if not any(fnmatch(norm, pat) for pat in policy.allowed_paths):
            violations.append(f"Path outside allowed frontend globs: {norm}")
    return len(violations) == 0, violations


def build_transformation_plan(
    *,
    spec: StructuredRequirementSpec,
    impact: ImpactAnalysisResult,
    policy: ProjectPolicy | None,
) -> TransformationPlanSpec:
    """Agent 4: Generate a structured transformation plan and validate all target paths against ProjectPolicy."""
    steps: list[PlannedStep] = []
    order = 1

    for comp in impact.directly_affected:
        steps.append(
            PlannedStep(
                step_order=order,
                action="modify_component",
                target_component=comp.name,
                target_file_path=comp.file_path,
                rationale=f"Apply requested changes to {comp.name}: {'; '.join(spec.required_changes[:3])}",
                preserve_invariants=spec.preserve,
            )
        )
        order += 1

    for test_file in impact.affected_test_files[:5]:
        steps.append(
            PlannedStep(
                step_order=order,
                action="update_tests",
                target_component="TestSuite",
                target_file_path=test_file,
                rationale="Verify existing assertions and add coverage for modified UI behavior.",
                preserve_invariants=spec.acceptance_criteria,
            )
        )
        order += 1

    target_paths = [s.target_file_path for s in steps]
    # Note: test files might live under src/tests/** or alongside components; validate strictly against ProjectPolicy
    valid, violations = validate_paths_against_policy(target_paths, policy)

    if spec.out_of_scope_flags:
        valid = False
        violations.extend(spec.out_of_scope_flags)

    return TransformationPlanSpec(
        objective=spec.objective,
        strategy="ast_codemod_first",
        steps=steps,
        verification_checks=[
            "tsc --noEmit",
            "eslint",
            "vite build",
            "vitest / react-testing-library",
            "playwright visual & a11y checks",
        ],
        policy_validated=valid,
        policy_violations=violations,
    )
