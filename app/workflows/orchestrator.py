"""Workflow orchestration with durable state and versioned human approval.

The invariant that matters
--------------------------
**Approval is bound to a draft version.**  An approval records
``draft_version``; execution is refused unless ``workflow.approved_version ==
workflow.current_version``.  If the draft is revised after approval, the version
moves on, the old approval no longer matches, and a new one is required.  That
single check is what makes "approve then silently change the plan" impossible.

Everything is persisted (draft, checkpoints, approvals, runs) so a restart does
not lose an in-flight workflow, and every step writes a checkpoint before it acts.
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import (
    ApprovalRequiredError,
    LLMNotConfiguredError,
    NotFoundError,
    ValidationError,
)
from app.core.logging import get_logger
from app.db.models import (
    Approval,
    Document,
    Task,
    User,
    Workflow,
    WorkflowCheckpoint,
    WorkflowDraft,
    WorkflowRun,
)
from app.llm.schemas import Message
from app.rag.prompts import PROMPTS
from app.rag.retrieval import build_context
from app.services import activity
from app.services.knowledge_index import get_index
from app.workflows.state import ApprovalDecision, WorkflowStatus, assert_transition

logger = get_logger(__name__)

MAX_ACTIONS = 8


def draft_hash(summary: str, actions: list[dict]) -> str:
    """Stable fingerprint of a draft's content, used to detect drift."""
    canonical = json.dumps({"summary": summary, "actions": actions},
                           sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ access
def get_workflow(db: Session, user: User, workflow_id: str) -> Workflow:
    workflow = db.get(Workflow, workflow_id)
    if workflow is None:
        raise NotFoundError("Workflow not found", details={"workflow_id": workflow_id})
    if workflow.user_id != user.id and not (
        user.is_admin and workflow.organization_id == user.organization_id
    ):
        raise NotFoundError("Workflow not found", details={"workflow_id": workflow_id})
    return workflow


def latest_draft(db: Session, workflow: Workflow) -> WorkflowDraft:
    draft = db.execute(
        select(WorkflowDraft)
        .where(WorkflowDraft.workflow_id == workflow.id)
        .order_by(WorkflowDraft.version.desc())
        .limit(1)
    ).scalar_one_or_none()
    if draft is None:
        raise NotFoundError("This workflow has no draft", details={"workflow_id": workflow.id})
    return draft


# --------------------------------------------------------------- drafting
def _evidence_context(db: Session, user: User, request: str,
                      document_ids: list[str] | None) -> tuple[str, list[dict]]:
    hits = get_index().evidence(
        db, request or "key points and obligations", owner_id=user.id,
        document_ids=document_ids, is_admin=user.is_admin, final_k=5,
    )
    context = build_context(hits)
    sources = [
        {"source_number": number, "document_id": hit.chunk.document_id,
         "filename": hit.chunk.filename, "page": hit.chunk.page}
        for number, hit in enumerate(hits, start=1)
    ]
    return context, sources


def _parse_draft_json(text: str) -> dict[str, Any]:
    """Accept a JSON object even when it is wrapped in prose or a code fence."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```")[1] if "```" in cleaned[3:] else cleaned
        cleaned = cleaned.removeprefix("json").strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValidationError("The model did not return a JSON object for the workflow draft")
    try:
        payload = json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError as exc:
        raise ValidationError(f"The workflow draft was not valid JSON: {exc}") from exc
    if not isinstance(payload, dict) or "actions" not in payload:
        raise ValidationError("The workflow draft must contain a non-empty 'actions' array")
    return payload


def _heuristic_draft(request: str, context: str, sources: list[dict]) -> dict[str, Any]:
    """A draft assembled without a model, used only when none is configured.

    It is explicitly labelled ``heuristic`` so it is never mistaken for a model
    proposal.  It still produces a reviewable plan, which is the point of the
    approval flow.
    """
    first_source = sources[0]["filename"] if sources else "the knowledge base"
    return {
        "summary": (
            f"Heuristic draft (no LLM configured). Based on {len(sources)} retrieved passage(s) "
            f"from {first_source}, review the request: {request[:200]}"
        ),
        "actions": [
            {"type": "note", "title": "Review retrieved evidence",
             "detail": f"Check the {len(sources)} passage(s) this draft is based on.",
             "priority": "medium"},
            {"type": "task", "title": "Confirm scope with the requester",
             "detail": request[:400] or "Confirm what the workflow should produce.",
             "priority": "medium"},
            {"type": "summary", "title": "Produce the deliverable",
             "detail": "Summarise the approved scope with citations to the source pages.",
             "priority": "low"},
        ],
        "rationale": "Deterministic plan generated without a language model.",
        "generation_mode": "heuristic",
    }


async def generate_draft(
    db: Session,
    user: User,
    request: str,
    *,
    document_ids: list[str] | None = None,
    title: str = "",
) -> dict[str, Any]:
    """Ask the agent to propose a plan, grounded in the caller's own documents."""
    context, sources = _evidence_context(db, user, request, document_ids)

    from app.services import llm_gateway

    config = llm_gateway.resolve_config(db, user)
    if not config.configured:
        if not settings.allow_extractive_fallback:
            raise LLMNotConfiguredError(
                "Workflow drafting needs an LLM provider. Configure one in "
                "Settings → LLM configuration.",
                details={"provider": config.provider},
            )
        draft = _heuristic_draft(request, context, sources)
        draft["sources"] = sources
        return draft

    template = PROMPTS["workflow_draft"]
    messages = [
        Message(role="system", content=template.system),
        Message(role="user", content=template.user.format(
            context=context or "(no document evidence was found for this request)",
            request=request or "Propose a reasonable workflow for the attached documents.",
        )),
    ]
    llm_request = llm_gateway.build_request(
        messages, model=config.model, temperature=0.1,
        max_tokens=min(settings.max_output_tokens, 1200),
        response_format={"type": "json_object"},
    )
    response = await llm_gateway.complete(db, user, llm_request, operation="workflow_draft",
                                          config=config)
    payload = _parse_draft_json(response.text)
    actions = [action for action in payload.get("actions", []) if isinstance(action, dict)][:MAX_ACTIONS]
    if not actions:
        raise ValidationError("The model returned a workflow draft with no actions")
    return {
        "summary": str(payload.get("summary", ""))[:2000],
        "actions": actions,
        "rationale": str(payload.get("rationale", ""))[:2000],
        "sources": sources,
        "generation_mode": "llm",
        "provider": response.provider,
        "model": response.model,
        "usage": response.usage.as_dict(),
    }


async def create_workflow(
    db: Session,
    user: User,
    *,
    request: str,
    title: str = "",
    workflow_type: str = "document_summary",
    document_ids: list[str] | None = None,
) -> Workflow:
    """Create a workflow and its first draft, parked at ``awaiting_approval``."""
    if document_ids:
        for document_id in document_ids:
            if db.get(Document, document_id) is None:
                raise NotFoundError("Document not found", details={"document_id": document_id})

    draft_payload = await generate_draft(db, user, request, document_ids=document_ids, title=title)

    workflow = Workflow(
        user_id=user.id,
        organization_id=user.organization_id,
        title=(title or request[:80] or "Untitled workflow")[:200],
        workflow_type=workflow_type,
        request=request,
        document_id=document_ids[0] if document_ids else None,
        status=WorkflowStatus.AWAITING_APPROVAL,
        current_version=1,
    )
    db.add(workflow)
    db.flush()

    draft = WorkflowDraft(
        workflow_id=workflow.id,
        version=1,
        summary=draft_payload["summary"],
        actions=draft_payload["actions"],
        rationale=draft_payload.get("rationale", ""),
        content_hash=draft_hash(draft_payload["summary"], draft_payload["actions"]),
    )
    db.add(draft)
    db.add(Approval(workflow_id=workflow.id, draft_version=1,
                    decision=ApprovalDecision.PENDING))
    db.add(WorkflowCheckpoint(
        workflow_id=workflow.id, version=1, step="draft_created", status="completed",
        state={"generation_mode": draft_payload.get("generation_mode", "llm"),
               "actions": len(draft_payload["actions"]),
               "sources": draft_payload.get("sources", [])},
    ))
    db.commit()

    activity.log_activity(
        db, action="workflow.created", user=user, resource_type="workflow",
        resource_id=workflow.id, summary=f"Workflow created: {workflow.title}",
        details={"actions": len(draft_payload["actions"]),
                 "generation_mode": draft_payload.get("generation_mode", "llm")},
    )
    return workflow


# --------------------------------------------------------------- approval
def _pending_approval(db: Session, workflow: Workflow) -> Approval:
    approval = db.execute(
        select(Approval)
        .where(Approval.workflow_id == workflow.id, Approval.decision == ApprovalDecision.PENDING)
        .order_by(Approval.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if approval is None:
        raise ApprovalRequiredError(
            "This workflow has no pending approval. Revise the draft to request a new review.",
            details={"workflow_id": workflow.id},
        )
    return approval


async def approve_workflow(db: Session, user: User, workflow_id: str, note: str = "") -> Workflow:
    workflow = get_workflow(db, user, workflow_id)
    assert_transition(workflow.status, WorkflowStatus.APPROVED)
    approval = _pending_approval(db, workflow)

    # The approval must refer to the version currently on the table.
    if approval.draft_version != workflow.current_version:
        raise ApprovalRequiredError(
            f"The pending approval is for draft v{approval.draft_version}, but the current "
            f"draft is v{workflow.current_version}. Approve the current version.",
            details={"pending_version": approval.draft_version,
                     "current_version": workflow.current_version},
        )

    approval.decision = ApprovalDecision.APPROVED
    approval.decided_by = user.id
    approval.decided_at = datetime.now(timezone.utc)
    approval.note = note[:1000]
    workflow.approved_version = approval.draft_version
    workflow.status = WorkflowStatus.APPROVED
    db.add(WorkflowCheckpoint(
        workflow_id=workflow.id, version=workflow.current_version, step="approved",
        status="completed", state={"approved_by": user.email, "note": note[:500]},
    ))
    db.commit()

    activity.log_activity(
        db, action="workflow.approved", user=user, resource_type="workflow",
        resource_id=workflow.id,
        summary=f"Approved {workflow.title} (v{workflow.current_version})",
    )
    return await execute_workflow(db, user, workflow)


async def reject_workflow(db: Session, user: User, workflow_id: str, reason: str) -> Workflow:
    if not reason or not reason.strip():
        raise ValidationError("A rejection reason is required")
    workflow = get_workflow(db, user, workflow_id)
    assert_transition(workflow.status, WorkflowStatus.REJECTED)
    approval = _pending_approval(db, workflow)

    approval.decision = ApprovalDecision.REJECTED
    approval.decided_by = user.id
    approval.decided_at = datetime.now(timezone.utc)
    approval.reason = reason[:2000]
    workflow.status = WorkflowStatus.REJECTED
    db.add(WorkflowCheckpoint(
        workflow_id=workflow.id, version=workflow.current_version, step="rejected",
        status="completed", state={"reason": reason[:500], "rejected_by": user.email},
    ))
    db.commit()

    activity.log_activity(
        db, action="workflow.rejected", user=user, resource_type="workflow",
        resource_id=workflow.id, summary=f"Rejected {workflow.title}: {reason[:120]}",
        status="warning",
    )
    return workflow


async def revise_workflow(db: Session, user: User, workflow_id: str, feedback: str) -> Workflow:
    """Produce a new draft version from reviewer feedback. Approval resets."""
    if not feedback or not feedback.strip():
        raise ValidationError("Feedback is required to request changes")
    workflow = get_workflow(db, user, workflow_id)
    if workflow.status == WorkflowStatus.COMPLETED:
        raise ValidationError("A completed workflow cannot be revised. Create a new one.")

    previous = latest_draft(db, workflow)
    approval = db.execute(
        select(Approval)
        .where(Approval.workflow_id == workflow.id, Approval.decision == ApprovalDecision.PENDING)
        .order_by(Approval.created_at.desc()).limit(1)
    ).scalar_one_or_none()
    if approval is not None:
        approval.decision = ApprovalDecision.CHANGES_REQUESTED
        approval.decided_by = user.id
        approval.decided_at = datetime.now(timezone.utc)
        approval.note = feedback[:2000]

    combined_request = (
        f"{workflow.request}\n\nReviewer feedback on v{previous.version}: {feedback}"
    )
    draft_payload = await generate_draft(
        db, user, combined_request, document_ids=[workflow.document_id] if workflow.document_id else None
    )

    new_version = workflow.current_version + 1
    db.add(WorkflowDraft(
        workflow_id=workflow.id, version=new_version,
        summary=draft_payload["summary"], actions=draft_payload["actions"],
        rationale=draft_payload.get("rationale", ""),
        content_hash=draft_hash(draft_payload["summary"], draft_payload["actions"]),
    ))
    db.add(Approval(workflow_id=workflow.id, draft_version=new_version,
                    decision=ApprovalDecision.PENDING))
    workflow.current_version = new_version
    workflow.approved_version = None  # the previous approval no longer applies
    workflow.status = WorkflowStatus.AWAITING_APPROVAL
    db.add(WorkflowCheckpoint(
        workflow_id=workflow.id, version=new_version, step="revised", status="completed",
        state={"feedback": feedback[:500], "previous_version": previous.version},
    ))
    db.commit()

    activity.log_activity(
        db, action="workflow.changes_requested", user=user, resource_type="workflow",
        resource_id=workflow.id,
        summary=f"Changes requested on {workflow.title}; new draft v{new_version}",
    )
    return workflow


# -------------------------------------------------------------- execution
def _assert_approval_current(workflow: Workflow) -> None:
    if workflow.approved_version is None:
        raise ApprovalRequiredError(
            "This workflow has not been approved, so nothing may execute.",
            details={"workflow_id": workflow.id, "status": workflow.status},
        )
    if workflow.approved_version != workflow.current_version:
        raise ApprovalRequiredError(
            f"The approved version is v{workflow.approved_version} but the current draft is "
            f"v{workflow.current_version}. The draft changed after approval, so it must be "
            "approved again.",
            details={"approved_version": workflow.approved_version,
                     "current_version": workflow.current_version},
        )


async def execute_workflow(db: Session, user: User, workflow: Workflow) -> Workflow:
    """Run an approved draft. This is the only place side effects happen."""
    _assert_approval_current(workflow)
    assert_transition(workflow.status, WorkflowStatus.EXECUTING)
    draft = latest_draft(db, workflow)
    if draft.version != workflow.approved_version:
        raise ApprovalRequiredError(
            "The latest draft is not the approved one.",
            details={"latest": draft.version, "approved": workflow.approved_version},
        )

    workflow.status = WorkflowStatus.EXECUTING
    run = WorkflowRun(workflow_id=workflow.id, version=draft.version, status="running")
    db.add(run)
    db.commit()

    started = time.perf_counter()
    results: list[dict[str, Any]] = []
    try:
        for index, action in enumerate(draft.actions, start=1):
            step = f"action_{index}"
            db.add(WorkflowCheckpoint(
                workflow_id=workflow.id, version=draft.version, step=step,
                status="started", state={"action": action},
            ))
            db.commit()

            outcome = _execute_action(db, user, workflow, action)
            results.append(outcome)
            db.add(WorkflowCheckpoint(
                workflow_id=workflow.id, version=draft.version, step=step,
                status="completed" if outcome["ok"] else "failed", state=outcome,
            ))
            db.commit()

        run.results = results
        run.status = "completed"
        run.finished_at = datetime.now(timezone.utc)
        workflow.status = WorkflowStatus.COMPLETED
        workflow.error = ""
        db.add(WorkflowCheckpoint(
            workflow_id=workflow.id, version=draft.version, step="completed",
            status="completed",
            state={"actions": len(results), "latency_ms": round((time.perf_counter() - started) * 1000, 1)},
        ))
        db.commit()

        activity.log_activity(
            db, action="workflow.executed", user=user, resource_type="workflow",
            resource_id=workflow.id,
            summary=f"Executed {workflow.title}: {len(results)} action(s)",
            details={"version": draft.version, "tasks_created": sum(1 for r in results if r.get("task_id"))},
        )
    except Exception as exc:
        run.status = "failed"
        run.error = f"{type(exc).__name__}: {exc}"
        run.finished_at = datetime.now(timezone.utc)
        workflow.status = WorkflowStatus.FAILED
        workflow.error = run.error
        db.commit()
        logger.exception("Workflow %s failed", workflow.id)
        activity.log_activity(
            db, action="workflow.failed", user=user, resource_type="workflow",
            resource_id=workflow.id, summary=f"{workflow.title} failed: {exc}"[:280],
            status="error",
        )
        raise
    return workflow


def _execute_action(db: Session, user: User, workflow: Workflow,
                    action: dict[str, Any]) -> dict[str, Any]:
    """One approved step. Every branch is an internal, reversible write."""
    action_type = (action.get("type") or "task").lower()
    title = str(action.get("title") or "Untitled action")[:240]

    if action_type in {"task", "note"}:
        task = Task(
            user_id=user.id,
            organization_id=user.organization_id,
            workflow_id=workflow.id,
            title=title,
            detail=str(action.get("detail") or "")[:4000],
            owner=str(action.get("owner") or "")[:120],
            priority=str(action.get("priority") or "medium"),
            source="workflow",
        )
        db.add(task)
        db.commit()
        return {"ok": True, "type": action_type, "title": title, "task_id": task.id}

    if action_type == "summary":
        # Stored as a task with the generated text in the detail field; no model
        # call happens at execution time, so an approval cannot turn into spend.
        task = Task(
            user_id=user.id,
            organization_id=user.organization_id,
            workflow_id=workflow.id,
            title=title,
            detail=str(action.get("detail") or "Deliverable from the approved workflow.")[:4000],
            owner=str(action.get("owner") or "")[:120],
            priority=str(action.get("priority") or "medium"),
            source="workflow",
        )
        db.add(task)
        db.commit()
        return {"ok": True, "type": "summary", "title": title, "task_id": task.id}

    return {"ok": False, "type": action_type, "title": title,
            "error": f"Action type '{action_type}' has no executor"}


async def resume_workflow(db: Session, user: User, workflow_id: str) -> Workflow:
    """Continue a workflow that stopped in ``executing`` or ``failed``."""
    workflow = get_workflow(db, user, workflow_id)
    if workflow.status == WorkflowStatus.COMPLETED:
        raise ValidationError("This workflow is already completed.")
    if workflow.status == WorkflowStatus.FAILED:
        workflow.status = WorkflowStatus.APPROVED  # roll back to the approved state
        db.commit()
    _assert_approval_current(workflow)
    return await execute_workflow(db, user, workflow)


def workflow_detail(db: Session, workflow: Workflow) -> dict:
    draft = latest_draft(db, workflow)
    approvals = db.execute(
        select(Approval).where(Approval.workflow_id == workflow.id).order_by(Approval.created_at)
    ).scalars().all()
    checkpoints = db.execute(
        select(WorkflowCheckpoint)
        .where(WorkflowCheckpoint.workflow_id == workflow.id)
        .order_by(WorkflowCheckpoint.created_at)
    ).scalars().all()
    runs = db.execute(
        select(WorkflowRun).where(WorkflowRun.workflow_id == workflow.id)
        .order_by(WorkflowRun.started_at)
    ).scalars().all()
    tasks = db.execute(
        select(Task).where(Task.workflow_id == workflow.id).order_by(Task.created_at)
    ).scalars().all()

    return {
        "id": workflow.id,
        "title": workflow.title,
        "request": workflow.request,
        "workflow_type": workflow.workflow_type,
        "status": workflow.status,
        "current_version": workflow.current_version,
        "approved_version": workflow.approved_version,
        "document_id": workflow.document_id,
        "error": workflow.error,
        "created_at": workflow.created_at.isoformat() if workflow.created_at else None,
        "updated_at": workflow.updated_at.isoformat() if workflow.updated_at else None,
        "draft": {
            "version": draft.version,
            "summary": draft.summary,
            "actions": draft.actions,
            "rationale": draft.rationale,
            "content_hash": draft.content_hash,
            "created_at": draft.created_at.isoformat() if draft.created_at else None,
        },
        "approval_required": workflow.status == WorkflowStatus.AWAITING_APPROVAL,
        "approvals": [
            {
                "id": row.id,
                "draft_version": row.draft_version,
                "decision": row.decision,
                "reason": row.reason,
                "note": row.note,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "decided_at": row.decided_at.isoformat() if row.decided_at else None,
            }
            for row in approvals
        ],
        "checkpoints": [
            {"step": row.step, "status": row.status, "version": row.version,
             "state": row.state, "created_at": row.created_at.isoformat() if row.created_at else None}
            for row in checkpoints
        ],
        "runs": [
            {"id": row.id, "version": row.version, "status": row.status,
             "results": row.results, "error": row.error,
             "started_at": row.started_at.isoformat() if row.started_at else None,
             "finished_at": row.finished_at.isoformat() if row.finished_at else None}
            for row in runs
        ],
        "tasks": [
            {"id": row.id, "title": row.title, "status": row.status,
             "priority": row.priority, "owner": row.owner}
            for row in tasks
        ],
    }


def list_workflows(db: Session, user: User, status: str = "", limit: int = 50) -> list[Workflow]:
    query = select(Workflow)
    if user.is_admin and user.organization_id:
        query = query.where(Workflow.organization_id == user.organization_id)
    else:
        query = query.where(Workflow.user_id == user.id)
    if status:
        query = query.where(Workflow.status == status)
    return list(db.execute(
        query.order_by(Workflow.created_at.desc()).limit(limit)
    ).scalars().all())
