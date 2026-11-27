"""Workflow lifecycle and the approval invariant.

The single most important behaviour in this file: an approval is bound to a draft
version, so a plan cannot be changed after it was approved and then executed.
"""
from __future__ import annotations

import pytest

from app.core.errors import ApprovalRequiredError, ValidationError, WorkflowStateError
from app.db.models import Approval, Task, Workflow, WorkflowDraft
from app.workflows import orchestrator
from app.workflows.state import WorkflowStatus, assert_transition

DRAFT = {
    "summary": "Review the vendor agreement and assign follow-up work.",
    "actions": [
        {"type": "task", "title": "Read the SLA clause", "priority": "high", "owner": "ops"},
        {"type": "task", "title": "Confirm renewal date", "priority": "medium"},
    ],
    "rationale": "The agreement auto-renews without 60 days notice.",
    "generation_mode": "llm",
    "sources": [],
}


@pytest.fixture(autouse=True)
def _stub_draft(monkeypatch):
    """Replace the model call with a fixed draft."""
    async def fake_generate(db, user, request, *, document_ids=None, title=""):
        return dict(DRAFT)

    monkeypatch.setattr(orchestrator, "generate_draft", fake_generate)


async def _workflow(db, user) -> Workflow:
    return await orchestrator.create_workflow(
        db, user, request="Prepare the vendor renewal", title="Vendor renewal"
    )


# ------------------------------------------------------------------ states
def test_illegal_transitions_are_refused():
    with pytest.raises(WorkflowStateError):
        assert_transition(WorkflowStatus.COMPLETED, WorkflowStatus.EXECUTING)
    with pytest.raises(WorkflowStateError):
        assert_transition(WorkflowStatus.REJECTED, WorkflowStatus.APPROVED)
    assert_transition(WorkflowStatus.AWAITING_APPROVAL, WorkflowStatus.APPROVED)


# ---------------------------------------------------------------- creation
async def test_create_workflow_parks_at_awaiting_approval(db, user):
    workflow = await _workflow(db, user)
    assert workflow.status == WorkflowStatus.AWAITING_APPROVAL
    assert workflow.current_version == 1
    assert workflow.approved_version is None

    draft = orchestrator.latest_draft(db, workflow)
    assert draft.version == 1
    assert len(draft.actions) == 2

    pending = db.query(Approval).filter(Approval.workflow_id == workflow.id).all()
    assert len(pending) == 1 and pending[0].decision == "pending"


async def test_creating_a_workflow_creates_no_tasks(db, user):
    workflow = await _workflow(db, user)
    assert db.query(Task).filter(Task.workflow_id == workflow.id).count() == 0


# ---------------------------------------------------------------- approval
async def test_approve_executes_and_creates_tasks(db, user):
    workflow = await _workflow(db, user)
    result = await orchestrator.approve_workflow(db, user, workflow.id, note="looks good")

    assert result.status == WorkflowStatus.COMPLETED
    assert result.approved_version == 1

    tasks = db.query(Task).filter(Task.workflow_id == workflow.id).all()
    assert len(tasks) == 2
    assert {task.title for task in tasks} == {"Read the SLA clause", "Confirm renewal date"}

    runs = orchestrator.workflow_detail(db, result)["runs"]
    assert runs and runs[0]["status"] == "completed"


async def test_reject_requires_a_reason_and_prevents_execution(db, user):
    workflow = await _workflow(db, user)
    with pytest.raises(ValidationError):
        await orchestrator.reject_workflow(db, user, workflow.id, reason="   ")

    result = await orchestrator.reject_workflow(db, user, workflow.id, reason="Wrong scope")
    assert result.status == WorkflowStatus.REJECTED

    with pytest.raises(WorkflowStateError):
        await orchestrator.approve_workflow(db, user, workflow.id)
    assert db.query(Task).filter(Task.workflow_id == workflow.id).count() == 0


async def test_double_approval_is_refused(db, user):
    workflow = await _workflow(db, user)
    await orchestrator.approve_workflow(db, user, workflow.id)
    with pytest.raises(WorkflowStateError):
        await orchestrator.approve_workflow(db, user, workflow.id)


# ---------------------------------------------------------------- revision
async def test_revise_creates_a_new_version_and_invalidates_the_old_approval(db, user):
    workflow = await _workflow(db, user)
    revised = await orchestrator.revise_workflow(db, user, workflow.id, feedback="Add a legal review step")

    assert revised.current_version == 2
    assert revised.approved_version is None
    assert revised.status == WorkflowStatus.AWAITING_APPROVAL

    versions = [draft.version for draft in
                db.query(WorkflowDraft).filter(WorkflowDraft.workflow_id == workflow.id).all()]
    assert versions == [1, 2]

    decisions = [row.decision for row in
                 db.query(Approval).filter(Approval.workflow_id == workflow.id).all()]
    assert decisions == ["changes_requested", "pending"]


async def test_execution_is_blocked_when_the_approved_version_is_stale(db, user):
    workflow = await _workflow(db, user)
    # Approve v1 (which executes), then force a revision so v2 becomes current.
    await orchestrator.approve_workflow(db, user, workflow.id)
    db.refresh(workflow)

    workflow.status = WorkflowStatus.AWAITING_APPROVAL
    workflow.current_version = 2
    workflow.approved_version = 1
    db.commit()

    with pytest.raises(ApprovalRequiredError) as excinfo:
        await orchestrator.execute_workflow(db, user, workflow)
    assert "must be approved again" in excinfo.value.message


async def test_approval_for_a_different_version_is_refused(db, user):
    workflow = await _workflow(db, user)
    # Simulate a draft that moved on without a fresh approval request.
    workflow.current_version = 3
    db.commit()

    with pytest.raises(ApprovalRequiredError) as excinfo:
        await orchestrator.approve_workflow(db, user, workflow.id)
    assert "current version" in excinfo.value.message


# ------------------------------------------------------------------ access
async def test_another_user_cannot_see_or_approve_the_workflow(db, user, admin):
    from app.core.errors import NotFoundError
    from app.core.security import hash_password
    from app.db.models import User

    workflow = await _workflow(db, user)
    other = User(organization_id=user.organization_id, email="other-user@example.com",
                 password_hash=hash_password("Password123"), role="user")
    db.add(other)
    db.commit()

    with pytest.raises(NotFoundError):
        orchestrator.get_workflow(db, other, workflow.id)
    with pytest.raises(NotFoundError):
        await orchestrator.approve_workflow(db, other, workflow.id)


# ---------------------------------------------------------------- recovery
async def test_resume_refuses_a_completed_workflow(db, user):
    workflow = await _workflow(db, user)
    await orchestrator.approve_workflow(db, user, workflow.id)
    with pytest.raises(ValidationError):
        await orchestrator.resume_workflow(db, user, workflow.id)


async def test_checkpoints_are_written_for_every_step(db, user):
    workflow = await _workflow(db, user)
    detail = orchestrator.workflow_detail(db, workflow)
    steps = [checkpoint["step"] for checkpoint in detail["checkpoints"]]
    assert "draft_created" in steps

    await orchestrator.approve_workflow(db, user, workflow.id)
    detail = orchestrator.workflow_detail(db, workflow)
    steps = [checkpoint["step"] for checkpoint in detail["checkpoints"]]
    assert "approved" in steps
    assert "action_1" in steps and "action_2" in steps
    assert "completed" in steps


async def test_heuristic_draft_is_used_and_labelled_when_no_provider(monkeypatch, db, user):
    # Restore the real drafting function for this test.
    import importlib

    from app.core.config import settings

    module = importlib.reload(orchestrator)
    monkeypatch.setattr(settings, "llm_api_key", "")
    monkeypatch.setattr(settings, "allow_extractive_fallback", True)

    workflow = await module.create_workflow(db, user, request="Summarise the handbook")
    detail = module.workflow_detail(db, workflow)
    assert detail["draft"]["actions"]
    assert "Heuristic draft" in detail["draft"]["summary"]
    monkeypatch.setattr(orchestrator, "generate_draft", module.generate_draft)
