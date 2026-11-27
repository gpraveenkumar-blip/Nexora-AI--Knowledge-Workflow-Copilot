"""Activity history, overview metrics and the dashboard aggregates.

Every figure is a count or a sum from the database.  Where a number is not
available (for example, cost for a provider with no published price) the payload
says so instead of inventing a value.
"""
from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.agents.graph import engine_name
from app.api.deps import DB, CurrentUser
from app.core.config import settings
from app.db.database import database_health
from app.db.models import (
    AgentExecution,
    Approval,
    Conversation,
    Document,
    EvaluationRun,
    Task,
    Workflow,
)
from app.rag.embeddings import embedding_status
from app.rag.retrieval import retrieval_health
from app.rag.vector_store import backend_name
from app.services import activity
from app.services import usage as usage_service
from app.services.knowledge_index import get_index
from app.services.provider_settings import public_provider_status

router = APIRouter(tags=["activity"])


@router.get("/activity", summary="Recent system events")
def recent_activity(user: CurrentUser, db: DB, limit: int = Query(default=50, ge=1, le=200),
                    action: str = Query(default="")):
    return {"events": activity.recent_activity(db, user, limit=limit, action=action)}


@router.get("/overview", summary="Dashboard metrics, all measured")
def overview(user: CurrentUser, db: DB):
    def count(model, owner_column=None) -> int:
        query = select(func.count(model.id))
        if owner_column is not None and not user.is_admin:
            query = query.where(owner_column == user.id)
        return int(db.execute(query).scalar_one())

    documents = count(Document, Document.owner_id)
    chunk_query = select(func.coalesce(func.sum(Document.chunk_count), 0))
    if not user.is_admin:
        chunk_query = chunk_query.where(Document.owner_id == user.id)
    chunks = int(db.execute(chunk_query).scalar_one())
    conversations = count(Conversation, Conversation.user_id)
    workflows = count(Workflow, Workflow.user_id)
    executions = count(AgentExecution, AgentExecution.user_id)
    tasks = count(Task, Task.user_id)
    evaluations = count(EvaluationRun, EvaluationRun.user_id)

    approval_query = select(func.count(Approval.id)).join(
        Workflow, Workflow.id == Approval.workflow_id
    ).where(Approval.decision == "pending")
    if not user.is_admin:
        approval_query = approval_query.where(Workflow.user_id == user.id)
    pending_approvals = int(db.execute(approval_query).scalar_one())

    usage = usage_service.usage_summary(db, user, days=30)
    index = get_index().status()
    database = database_health()
    llm = public_provider_status(db, user)

    failed_query = select(func.count(Document.id)).where(Document.status == "failed")
    if not user.is_admin:
        failed_query = failed_query.where(Document.owner_id == user.id)
    failed_documents = int(db.execute(failed_query).scalar_one())

    health_notes = []
    if not database.get("ok"):
        health_notes.append("Database unreachable")
    if not llm.get("configured"):
        health_notes.append("No LLM provider configured")
    if embedding_status()["provider"] == "hashing":
        health_notes.append("Embeddings on the hashing fallback")
    if failed_documents:
        health_notes.append(f"{failed_documents} document(s) failed to index")

    return {
        "documents": documents,
        "chunks": chunks,
        "conversations": conversations,
        "workflows": workflows,
        "agent_executions": executions,
        "tasks": tasks,
        "evaluations": evaluations,
        "pending_approvals": pending_approvals,
        "failed_documents": failed_documents,
        "usage": usage,
        "system": {
            "status": "degraded" if health_notes else "ok",
            "notes": health_notes,
            "database": database,
            "vector_backend": backend_name(),
            "index": {"chunks": index["chunks"], "loaded": index["loaded"]},
            "embedding": embedding_status(),
            "retrieval": retrieval_health(),
            "agent_engine": engine_name(),
            "environment": settings.environment,
            "version": settings.app_version,
        },
        "provider": llm,
        "recent_activity": activity.recent_activity(db, user, limit=10),
    }
