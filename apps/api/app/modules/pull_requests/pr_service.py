from dataclasses import dataclass
from typing import Any

from app.modules.requirements.models import ChangeRequest, TransformationCycle
from app.modules.testing.models import TestRun
from app.modules.transformation.models import FileChange, SecurityEvent
from app.modules.visual.models import VisualComparison


@dataclass(frozen=True)
class GeneratedPrEvidence:
    title: str
    markdown_body: str
    changed_files_summary: list[dict[str, Any]]
    test_summary: dict[str, Any]
    visual_summary: dict[str, Any]
    risk_assessment: str


def assess_transformation_risk(
    *,
    file_changes: list[FileChange],
    test_runs: list[TestRun],
    visual_comparisons: list[VisualComparison],
    security_events: list[SecurityEvent],
) -> str:
    """Assess deterministic delivery risk level for human reviewers."""
    if security_events:
        return "critical"
    if any(tr.status != "passed" for tr in test_runs) or any(not vc.passed for vc in visual_comparisons):
        return "high"
    total_churn = sum(fc.additions + fc.deletions for fc in file_changes)
    if len(file_changes) >= 8 or total_churn >= 250 or not test_runs:
        return "medium"
    return "low"


def build_review_and_reporting_evidence(
    *,
    change_request: ChangeRequest,
    cycles: list[TransformationCycle],
    file_changes: list[FileChange],
    test_runs: list[TestRun],
    visual_comparisons: list[VisualComparison],
    security_events: list[SecurityEvent],
    base_branch: str,
    branch_name: str,
    base_commit_sha: str,
    head_commit_sha: str,
    custom_title: str | None = None,
) -> GeneratedPrEvidence:
    """Assemble PR markdown description and structured evidence via ReviewAndReportingAgent."""
    title = custom_title or f"[EFTP] {change_request.title}"

    changed_files_summary = [
        {
            "file_path": fc.file_path,
            "change_type": fc.change_type,
            "additions": fc.additions,
            "deletions": fc.deletions,
            "policy_status": fc.policy_status,
        }
        for fc in file_changes
    ]

    passed_runs = sum(1 for tr in test_runs if tr.status == "passed")
    failed_runs = sum(1 for tr in test_runs if tr.status != "passed")
    test_summary: dict[str, Any] = {
        "total_runs": len(test_runs),
        "passed_runs": passed_runs,
        "failed_runs": failed_runs,
        "all_passed": len(test_runs) > 0 and failed_runs == 0,
        "suites": [
            {
                "suite_type": tr.suite_type,
                "status": tr.status,
                "duration_ms": tr.duration_ms,
                "summary": tr.summary_json,
            }
            for tr in test_runs
        ],
    }

    passed_visuals = sum(1 for vc in visual_comparisons if vc.passed)
    failed_visuals = sum(1 for vc in visual_comparisons if not vc.passed)
    visual_summary: dict[str, Any] = {
        "total_viewports": len(visual_comparisons),
        "passed_viewports": passed_visuals,
        "failed_viewports": failed_visuals,
        "all_passed": len(visual_comparisons) > 0 and failed_visuals == 0,
        "viewports": [
            {
                "viewport": vc.viewport,
                "width": vc.width,
                "height": vc.height,
                "pixel_diff_ratio": vc.pixel_diff_ratio,
                "threshold": vc.threshold,
                "passed": vc.passed,
            }
            for vc in visual_comparisons
        ],
    }

    risk_assessment = assess_transformation_risk(
        file_changes=file_changes,
        test_runs=test_runs,
        visual_comparisons=visual_comparisons,
        security_events=security_events,
    )

    lines: list[str] = [
        f"## {title}",
        "",
        "### 1. Transformation Objective",
        change_request.description.strip(),
        "",
        "### 2. Commit & Branch Metadata",
        f"- **Base Branch:** `{base_branch}` (`{base_commit_sha}`)",
        f"- **Head Branch:** `{branch_name}` (`{head_commit_sha}`)",
        f"- **Risk Assessment:** `{risk_assessment.upper()}`",
        "- **Human Review Policy:** Mandatory human approval required (`automatic_merge=False`). "
        f"Approval is bound to commit `{head_commit_sha}`.",
        "",
        "### 3. Changed Frontend Files",
    ]

    if changed_files_summary:
        lines.append("| File | Change | Diff | Policy |")
        lines.append("| --- | --- | --- | --- |")
        for item in changed_files_summary:
            lines.append(
                f"| `{item['file_path']}` | {item['change_type']} | "
                f"+{item['additions']} / -{item['deletions']} | `{item['policy_status']}` |"
            )
    else:
        lines.append("_No file changes recorded._")

    lines.extend(["", "### 4. Automated Test Validation"])
    if test_runs:
        lines.append(f"- **Executed Suites:** {len(test_runs)} (`{passed_runs}` passed, `{failed_runs}` failed)")
        for tr in test_runs:
            lines.append(f"- `{tr.suite_type}`: **{tr.status.upper()}** ({tr.duration_ms} ms)")
    else:
        lines.append("_No automated test runs recorded yet._")

    lines.extend(["", "### 5. Multi-Viewport Visual Comparison"])
    if visual_comparisons:
        lines.append(
            f"- **Viewports Checked:** {len(visual_comparisons)} (`{passed_visuals}` passed, `{failed_visuals}` failed)"
        )
        for vc in visual_comparisons:
            lines.append(
                f"- `{vc.viewport}` ({vc.width}x{vc.height}): diff `{vc.pixel_diff_ratio:.4f}` "
                f"(threshold `{vc.threshold:.4f}`) — **{'PASS' if vc.passed else 'FAIL'}**"
            )
    else:
        lines.append("_No visual comparison runs recorded yet._")

    lines.extend(["", "### 6. Transformation Cycle History"])
    if cycles:
        for cyc in sorted(cycles, key=lambda c: c.cycle_number):
            lines.append(
                f"- **Cycle {cyc.cycle_number}:** status=`{cyc.status}`, repair_attempts=`{cyc.repair_attempts}`"
            )
    else:
        lines.append("- Cycle 1")

    return GeneratedPrEvidence(
        title=title,
        markdown_body="\n".join(lines),
        changed_files_summary=changed_files_summary,
        test_summary=test_summary,
        visual_summary=visual_summary,
        risk_assessment=risk_assessment,
    )
