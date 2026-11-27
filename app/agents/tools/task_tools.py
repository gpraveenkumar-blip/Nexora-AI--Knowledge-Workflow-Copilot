"""Task creation inside NEXORA. Internal, reversible, still audited."""
from __future__ import annotations

from typing import Any

from app.agents.registry import Tool, ToolContext
from app.db.models import Task
from app.services import activity


async def _create_task(context: ToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
    task = Task(
        user_id=context.user.id,
        organization_id=context.user.organization_id,
        title=arguments["title"][:240],
        detail=arguments.get("detail", ""),
        owner=arguments.get("owner", "")[:120],
        priority=arguments.get("priority", "medium"),
        source="agent",
    )
    context.db.add(task)
    context.db.commit()
    activity.log_activity(
        context.db, action="tool.executed", user=context.user, resource_type="task",
        resource_id=task.id, summary=f"Task created: {task.title}",
        details={"tool": "create_task", "priority": task.priority},
    )
    return {"task_id": task.id, "title": task.title, "priority": task.priority,
            "owner": task.owner, "status": task.status}


CREATE_TASK = Tool(
    name="create_task",
    description=(
        "Create a task in the workspace. Use it when the user asks to be reminded, to assign "
        "work, or when a document implies an action item. This only writes an internal record; "
        "nothing is sent to anyone."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Short imperative title",
                      "maxLength": 240},
            "detail": {"type": "string", "description": "What needs doing and why",
                       "maxLength": 2000},
            "owner": {"type": "string", "description": "Who owns it (role or name)",
                      "maxLength": 120},
            "priority": {"type": "string", "enum": ["low", "medium", "high"]},
        },
        "required": ["title"],
        "additionalProperties": False,
    },
    output_schema={"type": "object", "properties": {"task_id": {"type": "string"}}},
    handler=_create_task,
    permissions=["write:tasks"],
    risk_level="medium",
)
