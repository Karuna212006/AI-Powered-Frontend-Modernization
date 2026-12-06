from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

from temporalio import activity, workflow


class WorkflowState(StrEnum):
    SUBMITTED = "Submitted"
    ANALYZING = "Analyzing"
    PLANNING = "Planning"
    TRANSFORMING = "Transforming"
    TESTING = "Testing"
    VISUAL_VALIDATION = "Visual validation"
    REPAIRING = "Repairing"
    PR_CREATED = "PR created"
    AWAITING_REVIEW = "Awaiting review"
    CHANGES_REQUESTED = "Changes requested"
    APPROVED = "Approved"
    REJECTED = "Rejected"
    MERGED = "Merged"
    FAILED = "Failed"
    CANCELLED = "Cancelled"


@dataclass
class TransformationWorkflowInput:
    change_request_id: str
    organization_id: str
    project_id: str
    max_cycles: int = 3


@dataclass
class TransformationWorkflowStatus:
    change_request_id: str
    state: str
    current_cycle: int
    repair_attempts: int
    human_decision: str | None = None


@activity.defn
async def run_planning_stage_activity(change_request_id: str) -> str:
    return f"Planned:{change_request_id}"


@workflow.defn
class FrontendTransformationWorkflow:
    """Durable Temporal workflow managing the 3-cycle frontend transformation and human approval gate."""

    def __init__(self) -> None:
        self._state = WorkflowState.SUBMITTED.value
        self._current_cycle = 1
        self._repair_attempts = 0
        self._human_decision: str | None = None
        self._cancelled = False

    @workflow.signal
    def submit_human_decision(self, decision: str) -> None:
        self._human_decision = decision

    @workflow.signal
    def cancel_transformation(self) -> None:
        self._cancelled = True
        self._state = WorkflowState.CANCELLED.value

    @workflow.query
    def get_status(self) -> TransformationWorkflowStatus:
        return TransformationWorkflowStatus(
            change_request_id="",
            state=self._state,
            current_cycle=self._current_cycle,
            repair_attempts=self._repair_attempts,
            human_decision=self._human_decision,
        )

    @workflow.run
    async def run(self, params: TransformationWorkflowInput) -> TransformationWorkflowStatus:
        self._state = WorkflowState.ANALYZING.value
        if self._cancelled:
            return TransformationWorkflowStatus(
                change_request_id=params.change_request_id,
                state=WorkflowState.CANCELLED.value,
                current_cycle=self._current_cycle,
                repair_attempts=self._repair_attempts,
            )

        self._state = WorkflowState.PLANNING.value
        await workflow.execute_activity(
            run_planning_stage_activity,
            params.change_request_id,
            start_to_close_timeout=timedelta(minutes=2),
        )

        # Phase 6-8 will continue into Transforming -> Testing -> Visual Validation -> PR -> Awaiting Review
        self._state = WorkflowState.AWAITING_REVIEW.value
        await workflow.wait_condition(lambda: self._human_decision is not None or self._cancelled)

        if self._cancelled:
            final_state = WorkflowState.CANCELLED.value
        elif self._human_decision == "approved":
            final_state = WorkflowState.APPROVED.value
        else:
            final_state = WorkflowState.REJECTED.value

        self._state = final_state
        return TransformationWorkflowStatus(
            change_request_id=params.change_request_id,
            state=final_state,
            current_cycle=self._current_cycle,
            repair_attempts=self._repair_attempts,
            human_decision=self._human_decision,
        )
