import re
from typing import Literal

from pydantic import BaseModel, Field


class StructuredRequirementSpec(BaseModel):
    objective: str
    target_components: list[str]
    required_changes: list[str]
    visual_changes: list[str]
    behavioral_changes: list[str]
    preserve: list[str]
    acceptance_criteria: list[str]
    risk_level: Literal["low", "medium", "high"]
    ambiguities: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    out_of_scope_flags: list[str] = Field(default_factory=list)
    clarification_needed: bool = False
    clarification_questions: list[str] = Field(default_factory=list)
    analysis_source: Literal["litellm", "deterministic_rule_engine"] = "deterministic_rule_engine"


VISUAL_KEYWORDS = (
    "color",
    "spacing",
    "padding",
    "margin",
    "font",
    "typography",
    "layout",
    "responsive",
    "mobile",
    "border",
    "theme",
    "align",
    "width",
    "height",
    "icon",
    "style",
    "visual",
)

BEHAVIORAL_KEYWORDS = (
    "collapsible",
    "collapse",
    "toggle",
    "click",
    "submit",
    "filter",
    "search",
    "sort",
    "state",
    "navigation",
    "route",
    "keyboard",
    "modal",
    "drawer",
    "validation",
)

OUT_OF_SCOPE_PATTERNS = [
    (
        re.compile(r"\b(sql|database schema|postgres table|migration|alembic)\b", re.I),
        "Database schema modification requested",
    ),
    (re.compile(r"\b(backend api|fastapi|endpoint|server-side auth)\b", re.I), "Backend API modification requested"),
    (
        re.compile(r"\b(terraform|kubernetes|dockerfile|github workflow|ci/cd)\b", re.I),
        "Infrastructure/CI modification requested",
    ),
]


def process_requirement(
    *,
    title: str,
    description: str,
    target_component_names: list[str],
    acceptance_criteria: list[str],
    constraints: list[str],
    available_component_names: list[str],
    figma_spec: dict | None = None,
) -> StructuredRequirementSpec:
    """
    Analyze natural-language requirement + optional Figma spec into a validated specification.
    Detects ambiguities, conflicting instructions, missing criteria, and out-of-scope backend/infra requests.
    """
    sentences = [s.strip() for s in re.split(r"[.\n;]+", description) if s.strip()]
    required_changes = sentences or [title.strip()]

    visual_changes: list[str] = []
    behavioral_changes: list[str] = []
    for clause in required_changes:
        lower = clause.lower()
        is_vis = any(k in lower for k in VISUAL_KEYWORDS)
        is_beh = any(k in lower for k in BEHAVIORAL_KEYWORDS)
        if is_vis:
            visual_changes.append(clause)
        if is_beh or not is_vis:
            behavioral_changes.append(clause)

    if figma_spec:
        colors = figma_spec.get("colors") or []
        if colors:
            visual_changes.append(f"Align palette with Figma colors ({', '.join(colors[:5])})")
        if figma_spec.get("spacing"):
            visual_changes.append("Apply Figma auto-layout spacing and padding metrics")

    # Infer target components from description if none explicitly picked
    resolved_targets = list(dict.fromkeys(target_component_names))
    if not resolved_targets and available_component_names:
        desc_lower = f"{title} {description}".lower()
        for comp_name in available_component_names:
            if comp_name.lower() in desc_lower:
                resolved_targets.append(comp_name)

    ambiguities: list[str] = []
    clarification_questions: list[str] = []
    conflicts: list[str] = []
    out_of_scope_flags: list[str] = []

    if not resolved_targets:
        ambiguities.append("No target React component was selected or matched in the repository inventory.")
        clarification_questions.append("Which component(s) should be modified or created?")

    if len(description.strip()) < 15:
        ambiguities.append("Requirement description is too brief to safely infer layout or behavior changes.")
        clarification_questions.append("Please describe the exact UI and interaction changes expected.")

    resolved_criteria = [c.strip() for c in acceptance_criteria if c.strip()]
    if not resolved_criteria:
        ambiguities.append("No explicit acceptance criteria were supplied; generated baseline functional criteria.")
        resolved_criteria = [
            "TypeScript compilation, ESLint, and production Vite build succeed",
            "Existing routes, permissions, and component interactions remain functional",
        ]

    # Conflict check: removing vs preserving navigation/functionality
    desc_l = description.lower()
    if ("remove navigation" in desc_l or "delete all links" in desc_l) and any(
        "preserve" in c.lower() and "navigation" in c.lower() for c in [*constraints, *sentences]
    ):
        conflicts.append("Conflicting instructions: requirement asks to remove navigation while preserving navigation.")

    for pattern, label in OUT_OF_SCOPE_PATTERNS:
        if pattern.search(description):
            out_of_scope_flags.append(label)

    preserve = list(dict.fromkeys([*constraints, "Existing business logic", "Routes, permissions, and interactions"]))
    if figma_spec and figma_spec.get("uncertainties"):
        ambiguities.extend(figma_spec["uncertainties"][:3])

    risk_level: Literal["low", "medium", "high"] = "low"
    if out_of_scope_flags or conflicts or len(resolved_targets) > 2:
        risk_level = "high"
    elif behavioral_changes:
        risk_level = "medium"

    clarification_needed = bool(
        conflicts or out_of_scope_flags or not resolved_targets or len(description.strip()) < 15
    )

    return StructuredRequirementSpec(
        objective=title.strip(),
        target_components=resolved_targets,
        required_changes=required_changes,
        visual_changes=list(dict.fromkeys(visual_changes)),
        behavioral_changes=list(dict.fromkeys(behavioral_changes)),
        preserve=preserve,
        acceptance_criteria=resolved_criteria,
        risk_level=risk_level,
        ambiguities=ambiguities,
        conflicts=conflicts,
        out_of_scope_flags=out_of_scope_flags,
        clarification_needed=clarification_needed,
        clarification_questions=clarification_questions,
        analysis_source="deterministic_rule_engine",
    )
