"""Tool registry: what the agent can do, and how risky each tool is."""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.agents.policy import PERMISSIONS, ToolPolicy
from app.agents.runner import tool_catalogue
from app.api.deps import DB, AdminUser
from app.db.models import ToolExecution

router = APIRouter(prefix="/tools", tags=["tools"])


@router.get("", summary="Every registered tool with its schema and policy")
def list_tools(user: AdminUser, db: DB):
    policy = ToolPolicy.for_user(user.role)
    tools = tool_catalogue()

    stats: dict[str, dict] = {}
    try:
        rows = (
            db.query(ToolExecution.tool_name, ToolExecution.status)
            .order_by(ToolExecution.created_at.desc())
            .limit(2000)
            .all()
        )
        for name, status in rows:
            entry = stats.setdefault(name, {"executions": 0, "errors": 0})
            entry["executions"] += 1
            entry["errors"] += 1 if status != "success" else 0
    except Exception:
        stats = {}

    for tool in tools:
        tool["execution_stats"] = stats.get(tool["name"], {"executions": 0, "errors": 0})
        tool["available_to_caller"] = all(
            permission in policy.allowed_permissions for permission in tool["permissions"]
        )

    return {
        "tools": tools,
        "permissions": [{"name": name, "description": description}
                        for name, description in PERMISSIONS.items()],
        "policy": policy.as_dict(),
    }


@router.get("/executions", summary="Recent tool executions")
def executions(user: AdminUser, db: DB, limit: int = Query(default=50, ge=1, le=200)):
    rows = (
        db.query(ToolExecution)
        .order_by(ToolExecution.created_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "executions": [
            {
                "id": row.id,
                "execution_id": row.execution_id,
                "tool": row.tool_name,
                "arguments": row.arguments,
                "status": row.status,
                "error": row.error,
                "risk_level": row.risk_level,
                "latency_ms": round(row.latency_ms, 1),
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]
    }
