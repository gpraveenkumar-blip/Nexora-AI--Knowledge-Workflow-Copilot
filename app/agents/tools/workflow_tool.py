"""Create a workflow draft from an agent's proposal.

The draft is stored and left at ``awaiting_approval``.  Nothing in it has been
executed: execution requires a human approval that is bound to this exact draft
version (see :mod:`app.workflows.orchestrator`).
"""
from __future__ import annotations

from typing import Any

from app.agents.registry import Tool, ToolContext
from app.db.models import Approval, Workflow, WorkflowCheckpoint, WorkflowDraft
from app.services import activity
from app.workflows.orchestrator import draft_hash


async def _create_workflow(context: ToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
    actions = arguments.get("actions") or []
    workflow = Workflow(
        user_id=context.user.id,
        organization_id=context.user.organization_id,
        title=arguments["title"][:200],
        workflow_type="agent_proposed",
        request=arguments.get("summary", ""),
        document_id=context.document_ids[0] if context.document_ids else None,
        status="awaiting_approval",
        current_version=1,
    )
    context.db.add(workflow)
    context.db.flush()

    draft = WorkflowDraft(
        workflow_id=workflow.id,
        version=1,
        summary=arguments.get("summary", ""),
        actions=actions,
        rationale=arguments.get("rationale", ""),
        content_hash=draft_hash(arguments.get("summary", ""), actions),
    )
    context.db.add(draft)
    context.db.add(Approval(workflow_id=workflow.id, draft_version=1, decision="pending"))
    context.db.add(WorkflowCheckpoint(
        workflow_id=workflow.id, version=1, step="draft_created", status="completed",
        state={"actions": len(actions), "source": "agent_tool"},
    ))
    context.db.commit()

    activity.log_activity(
        context.db, action="workflow.created", user=context.user, resource_type="workflow",
        resource_id=workflow.id, summary=f"Workflow drafted: {workflow.title}",
        details={"actions": len(actions), "requires_approval": True},
    )
    return {
        "workflow_id": workflow.id,
        "status": workflow.status,
        "actions": len(actions),
        "message": "Draft saved and waiting for human approval. Nothing has been executed.",
    }


CREATE_WORKFLOW = Tool(
    name="create_workflow",
    description=(
        "Propose a multi-step workflow for human approval. Use it when the user asks for a plan "
        "or a set of actions. The draft is NOT executed: a reviewer must approve it first."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "title": {"type": "string", "maxLength": 200},
            "summary": {"type": "string", "description": "What the workflow will achieve",
                        "maxLength": 2000},
            "rationale": {"type": "string", "description": "Why these steps follow from the evidence",
                          "maxLength": 2000},
            "actions": {
                "type": "array",
                "description": "Proposed steps",
                "maxItems": 8,
                "items": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string", "enum": ["task", "summary", "note"]},
                        "title": {"type": "string"},
                        "detail": {"type": "string"},
                        "owner": {"type": "string"},
                        "priority": {"type": "string", "enum": ["low", "medium", "high"]},
                    },
                    "required": ["title"],
                },
            },
        },
        "required": ["title", "actions"],
        "additionalProperties": False,
    },
    output_schema={"type": "object", "properties": {"workflow_id": {"type": "string"}}},
    handler=_create_workflow,
    permissions=["write:workflows"],
    risk_level="medium",
)
