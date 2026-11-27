"""Agent execution and inspection."""
from __future__ import annotations

from fastapi import APIRouter, Query, status

from app.agents.runner import list_agents, run_agent, serialise_execution, tool_catalogue
from app.api.deps import DB, AdminUser, CurrentUser
from app.core.errors import NotFoundError
from app.db.models import AgentExecution
from app.schemas.api import AgentExecutionResponse, AgentRunRequest

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("", summary="Available agents")
def agents():
    return {"agents": list_agents()}


@router.post("/run", response_model=AgentExecutionResponse, status_code=status.HTTP_201_CREATED,
             summary="Run an agent on a task")
async def run(payload: AgentRunRequest, user: CurrentUser, db: DB):
    execution = await run_agent(
        db, user, task=payload.task, agent=payload.agent,
        conversation_id=payload.conversation_id,
        document_ids=payload.document_ids or None,
        max_iterations=payload.max_iterations,
    )
    return serialise_execution(db, execution, include_internal=user.is_admin)


@router.get("/{execution_id}", response_model=AgentExecutionResponse,
            summary="One agent execution, with its full trace")
def get_execution(execution_id: str, user: CurrentUser, db: DB):
    execution = db.get(AgentExecution, execution_id)
    if execution is None or (
        execution.user_id != user.id
        and not (user.is_admin and execution.organization_id == user.organization_id)
    ):
        raise NotFoundError("Execution not found", details={"execution_id": execution_id})
    return serialise_execution(db, execution, include_internal=user.is_admin)


@router.get("/{execution_id}/trace", summary="Just the step trace")
def get_trace(execution_id: str, user: AdminUser, db: DB):
    execution = db.get(AgentExecution, execution_id)
    if execution is None or execution.user_id != user.id:
        raise NotFoundError("Execution not found", details={"execution_id": execution_id})
    return {"execution_id": execution.id, "trace": execution.trace or []}


@router.get("/history/recent", summary="Recent executions")
def recent(user: CurrentUser, db: DB, limit: int = Query(default=25, ge=1, le=100)):
    query = db.query(AgentExecution)
    if not user.is_admin:
        query = query.where(AgentExecution.user_id == user.id)
    rows = query.order_by(AgentExecution.started_at.desc()).limit(limit).all()
    return {
        "executions": [
            {
                "id": row.id,
                "agent": row.agent,
                "task": row.task[:200],
                "status": row.status,
                "iterations": row.iterations if user.is_admin else 0,
                "tools_used": (row.tools_used or []) if user.is_admin else [],
                "latency_ms": round(row.latency_ms, 1) if user.is_admin else 0.0,
                "started_at": row.started_at.isoformat() if row.started_at else None,
            }
            for row in rows
        ]
    }


@router.get("/tools/catalogue", summary="Tools the agent can call")
def tools(user: AdminUser):
    return {"tools": tool_catalogue()}
