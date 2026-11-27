"""Audit log / activity feed.

Every meaningful state change writes one row: who did it, to what, and how it
ended.  The Activity page reads this table, so the feed can only ever show things
that actually happened.  Failed actions are recorded too — a silent failure is
worse than a visible one.
"""
from __future__ import annotations

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.logging import get_logger, request_id_var
from app.db.models import AuditLog, User

logger = get_logger(__name__)

# Stable action names the frontend maps to icons and labels.
ACTIONS = {
    "user.registered": "Account created",
    "user.login": "Signed in",
    "document.uploaded": "Document uploaded",
    "document.indexed": "Document indexed",
    "document.failed": "Document processing failed",
    "document.deleted": "Document deleted",
    "document.reindexed": "Document re-indexed",
    "chat.answered": "Question answered",
    "chat.refused": "Question refused (no evidence)",
    "agent.executed": "Agent executed",
    "workflow.created": "Workflow created",
    "workflow.draft_created": "Workflow draft created",
    "workflow.approved": "Workflow approved",
    "workflow.rejected": "Workflow rejected",
    "workflow.changes_requested": "Changes requested",
    "workflow.executed": "Workflow executed",
    "workflow.failed": "Workflow failed",
    "tool.executed": "Tool executed",
    "provider.configured": "LLM provider configured",
    "provider.tested": "LLM provider tested",
    "evaluation.completed": "Evaluation completed",
    "settings.updated": "Settings updated",
    "settings.data_cleared": "Workspace data cleared",
    "security.denied": "Access denied",
}


def log_activity(
    db: Session,
    *,
    action: str,
    user: User | None = None,
    resource_type: str = "",
    resource_id: str = "",
    summary: str = "",
    details: dict | None = None,
    status: str = "success",
    ip_address: str = "",
    commit: bool = True,
) -> AuditLog:
    entry = AuditLog(
        user_id=user.id if user else None,
        organization_id=user.organization_id if user else None,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id or ""),
        summary=summary[:300],
        details=details or {},
        status=status,
        ip_address=ip_address,
        request_id=request_id_var.get(),
    )
    db.add(entry)
    if commit:
        try:
            db.commit()
        except Exception as exc:  # never let an audit write break the request
            db.rollback()
            logger.warning("Audit write failed for %s: %s", action, exc)
    return entry


def recent_activity(db: Session, user: User, limit: int = 50, action: str = "") -> list[dict]:
    """Admins see everything in their organization; users see their own events."""
    query = select(AuditLog)
    if not user.is_admin:
        query = query.where(AuditLog.user_id == user.id)
    elif user.organization_id:
        query = query.where(AuditLog.organization_id == user.organization_id)
    if action:
        query = query.where(AuditLog.action == action)
    rows = db.execute(query.order_by(desc(AuditLog.created_at)).limit(limit)).scalars().all()
    return [
        {
            "id": row.id,
            "action": row.action,
            "label": ACTIONS.get(row.action, row.action),
            "resource_type": row.resource_type,
            "resource_id": row.resource_id,
            "summary": row.summary,
            "status": row.status,
            "details": row.details or {},
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]
