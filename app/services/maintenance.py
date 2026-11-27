"""Workspace maintenance: selective clearing of files, index, and history.

Deletes only the requested data categories in foreign-key-safe order while always
preserving user accounts, organizations, encrypted LLM provider credentials, and
the registered tool catalogue.
"""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ValidationError
from app.core.logging import get_logger
from app.db.models import (
    AgentExecution,
    Approval,
    AuditLog,
    Conversation,
    Document,
    DocumentChunk,
    DocumentPage,
    EvaluationRun,
    LLMUsage,
    Message,
    Task,
    ToolExecution,
    User,
    Workflow,
    WorkflowCheckpoint,
    WorkflowDraft,
    WorkflowRun,
)
from app.observability.tracing import trace_file
from app.rag.embeddings import get_cache
from app.services import activity
from app.services.knowledge_index import get_index

logger = get_logger(__name__)

CONFIRM_PHRASE = "CLEAR"


def _unlink_files(directory: Path, *, keep_names: set[str] | None = None) -> int:
    """Remove files under ``directory`` while keeping ``.gitkeep`` and directories."""
    if not directory.exists():
        return 0
    keep = keep_names or {".gitkeep"}
    removed = 0
    for path in list(directory.rglob("*")):
        if path.is_file() and path.name not in keep:
            try:
                path.unlink()
                removed += 1
            except OSError as exc:
                logger.warning("Could not remove %s: %s", path, exc)
    return removed


def clear_workspace_data(
    db: Session,
    admin_user: User,
    *,
    confirm: str,
    clear_documents: bool = True,
    clear_chats: bool = True,
    clear_workflows: bool = True,
    clear_agents: bool = True,
    clear_evaluations: bool = True,
    clear_observability: bool = True,
    clear_activity: bool = True,
) -> dict:
    """Clear selected database tables and storage artefacts for an admin."""
    if (confirm or "").strip().upper() != CONFIRM_PHRASE:
        raise ValidationError(
            f"Confirmation mismatch. Send confirm='{CONFIRM_PHRASE}' to clear workspace data.",
            details={"expected": CONFIRM_PHRASE},
        )

    if not any((
        clear_documents,
        clear_chats,
        clear_workflows,
        clear_agents,
        clear_evaluations,
        clear_observability,
        clear_activity,
    )):
        raise ValidationError("Select at least one data category to clear.")

    cleared: dict[str, int] = {}
    files_removed = 0

    def _delete_table(model, label: str) -> int:
        result = db.execute(delete(model))
        count = int(result.rowcount or 0)
        cleared[label] = count
        return count

    # Delete child tables explicitly before parents so both SQLite and PostgreSQL
    # honour foreign-key constraints regardless of DB-level cascade configuration.
    if clear_chats:
        _delete_table(Message, "messages")
        _delete_table(Conversation, "conversations")

    if clear_workflows:
        _delete_table(Task, "tasks")
        _delete_table(WorkflowRun, "workflow_runs")
        _delete_table(WorkflowCheckpoint, "workflow_checkpoints")
        _delete_table(Approval, "approvals")
        _delete_table(WorkflowDraft, "workflow_drafts")
        _delete_table(Workflow, "workflows")

    if clear_agents:
        _delete_table(ToolExecution, "tool_executions")
        _delete_table(AgentExecution, "agent_executions")

    if clear_documents:
        # Detach any remaining conversations/workflows referencing documents first.
        if not clear_chats:
            db.execute(update(Conversation).values(document_id=None))
        if not clear_workflows:
            db.execute(update(Workflow).values(document_id=None))
        _delete_table(DocumentChunk, "document_chunks")
        _delete_table(DocumentPage, "document_pages")
        _delete_table(Document, "documents")

    if clear_evaluations:
        _delete_table(EvaluationRun, "evaluation_runs")

    if clear_observability:
        _delete_table(LLMUsage, "llm_usage")

    if clear_activity:
        _delete_table(AuditLog, "audit_logs")

    db.commit()

    # Clean filesystem artefacts after the DB transaction succeeds.
    if clear_documents:
        files_removed += _unlink_files(settings.resolve(settings.upload_dir))
        files_removed += _unlink_files(settings.resolve(settings.index_dir))
        try:
            get_cache().clear()
        except Exception as exc:
            logger.warning("Could not clear embedding cache: %s", exc)
        index = get_index()
        index.invalidate()
        index.rebuild(db)

    if clear_observability:
        tfile = trace_file()
        if tfile.exists():
            try:
                tfile.unlink()
                files_removed += 1
            except OSError as exc:
                logger.warning("Could not remove trace file %s: %s", tfile, exc)

    total_rows = sum(cleared.values())
    if not clear_activity:
        activity.log_activity(
            db,
            action="settings.data_cleared",
            user=admin_user,
            resource_type="workspace",
            summary=f"Cleared {total_rows} database row(s) and {files_removed} file(s)",
            details={"cleared": cleared, "files_removed": files_removed},
        )

    logger.info(
        "Workspace data cleared by %s: %d rows, %d files",
        admin_user.email,
        total_rows,
        files_removed,
    )
    return {
        "cleared": cleared,
        "total_rows_removed": total_rows,
        "files_removed": files_removed,
        "preserved": ["users", "organizations", "llm_providers", "tool_registry"],
        "message": (
            f"Cleared {total_rows} record(s) and {files_removed} stored file(s). "
            "User accounts and saved LLM provider keys were preserved."
        ),
    }
