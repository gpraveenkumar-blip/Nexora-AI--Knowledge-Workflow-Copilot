"""Workflow states and the transitions that are allowed between them.

Encoding the transitions here (rather than in the route handlers) means an
illegal move — executing a rejected draft, approving an obsolete version — is
impossible rather than merely discouraged.
"""
from __future__ import annotations

from app.core.compat import StrEnum
from app.core.errors import WorkflowStateError


class WorkflowStatus(StrEnum):
    DRAFT = "draft"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    CHANGES_REQUESTED = "changes_requested"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"


class ApprovalDecision(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CHANGES_REQUESTED = "changes_requested"


ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    WorkflowStatus.DRAFT: {WorkflowStatus.AWAITING_APPROVAL, WorkflowStatus.REJECTED},
    WorkflowStatus.AWAITING_APPROVAL: {
        WorkflowStatus.APPROVED,
        WorkflowStatus.REJECTED,
        WorkflowStatus.CHANGES_REQUESTED,
    },
    WorkflowStatus.CHANGES_REQUESTED: {WorkflowStatus.AWAITING_APPROVAL, WorkflowStatus.REJECTED},
    WorkflowStatus.APPROVED: {WorkflowStatus.EXECUTING},
    WorkflowStatus.EXECUTING: {WorkflowStatus.COMPLETED, WorkflowStatus.FAILED},
    WorkflowStatus.FAILED: {WorkflowStatus.EXECUTING, WorkflowStatus.REJECTED},
    WorkflowStatus.COMPLETED: set(),
    WorkflowStatus.REJECTED: set(),
}


def assert_transition(current: str, target: str) -> None:
    allowed = ALLOWED_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise WorkflowStateError(
            f"Cannot move a workflow from '{current}' to '{target}'. "
            f"Allowed from '{current}': {', '.join(sorted(allowed)) or 'nothing (final state)'}.",
            details={"current": current, "target": target},
        )


def is_terminal(status: str) -> bool:
    return status in {WorkflowStatus.COMPLETED, WorkflowStatus.REJECTED}
