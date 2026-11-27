"""Conversations and messages.

A conversation belongs to one user.  Messages store the answer, the citations,
the token usage and the generation mode, so reopening a chat shows exactly what
was produced — including whether it came from the model or the labelled
extractive fallback.
"""
from __future__ import annotations

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.text import truncate
from app.db.models import Conversation, Message, User
from app.llm.schemas import Message as LLMMessage


def get_conversation(db: Session, user: User, conversation_id: str) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None or (
        conversation.user_id != user.id
        and not (user.is_admin and conversation.organization_id == user.organization_id)
    ):
        raise NotFoundError("Conversation not found", details={"conversation_id": conversation_id})
    return conversation


def create_conversation(
    db: Session,
    user: User,
    *,
    title: str = "",
    document_id: str | None = None,
    provider: str = "",
    model: str = "",
) -> Conversation:
    conversation = Conversation(
        user_id=user.id,
        organization_id=user.organization_id,
        title=(title or "New conversation")[:200],
        document_id=document_id,
        provider=provider,
        model=model,
    )
    db.add(conversation)
    db.commit()
    return conversation


def ensure_conversation(
    db: Session,
    user: User,
    conversation_id: str | None,
    *,
    question: str,
    document_id: str | None,
    provider: str,
    model: str,
) -> Conversation:
    if conversation_id:
        conversation = get_conversation(db, user, conversation_id)
        conversation.provider = provider or conversation.provider
        conversation.model = model or conversation.model
        if document_id:
            conversation.document_id = document_id
        db.commit()
        return conversation
    return create_conversation(
        db, user, title=truncate(question.strip(), 80) or "New conversation",
        document_id=document_id, provider=provider, model=model,
    )


def add_message(db: Session, conversation: Conversation, *, role: str, content: str,
                **fields) -> Message:
    message = Message(conversation_id=conversation.id, role=role, content=content, **fields)
    db.add(message)
    conversation.message_count = (conversation.message_count or 0) + 1
    db.commit()
    return message


def history_messages(db: Session, conversation: Conversation, limit: int = 8) -> list[LLMMessage]:
    rows = db.execute(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(desc(Message.created_at))
        .limit(limit)
    ).scalars().all()
    return [LLMMessage(role=row.role, content=row.content) for row in reversed(rows)
            if row.role in {"user", "assistant"}]


def list_conversations(db: Session, user: User, limit: int = 50) -> list[Conversation]:
    return list(db.execute(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(desc(Conversation.updated_at))
        .limit(limit)
    ).scalars().all())


def conversation_messages(db: Session, conversation: Conversation) -> list[Message]:
    return list(db.execute(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at)
    ).scalars().all())


def rename_conversation(db: Session, user: User, conversation_id: str, title: str) -> Conversation:
    conversation = get_conversation(db, user, conversation_id)
    conversation.title = title.strip()[:200] or conversation.title
    db.commit()
    return conversation


def delete_conversation(db: Session, user: User, conversation_id: str) -> None:
    conversation = get_conversation(db, user, conversation_id)
    db.delete(conversation)
    db.commit()


def serialise_conversation(conversation: Conversation) -> dict:
    return {
        "id": conversation.id,
        "title": conversation.title,
        "document_id": conversation.document_id,
        "provider": conversation.provider,
        "model": conversation.model,
        "message_count": conversation.message_count,
        "created_at": conversation.created_at.isoformat() if conversation.created_at else None,
        "updated_at": conversation.updated_at.isoformat() if conversation.updated_at else None,
    }


def serialise_message(message: Message) -> dict:
    trace_metadata: dict = {}
    recommended_questions: list[str] = []
    trace_id = getattr(message, "trace_id", "") or ""
    if message.role == "assistant" and trace_id:
        try:
            from app.observability.tracing import find_pipeline_trace

            found = find_pipeline_trace(trace_id)
            if found:
                trace_metadata = found
                recommended_questions = list(found.get("recommended_questions") or [])
        except Exception:
            pass

    return {
        "id": message.id,
        "role": message.role,
        "content": message.content,
        "citations": message.citations or [],
        "provider": message.provider,
        "model": message.model,
        "input_tokens": message.input_tokens,
        "output_tokens": message.output_tokens,
        "cost_usd": round(message.cost_usd, 8),
        "latency_ms": round(message.latency_ms, 1),
        "chunk_count": message.chunk_count,
        "refused": message.refused,
        "generation_mode": message.generation_mode,
        "trace_id": trace_id,
        "recommended_questions": recommended_questions,
        "trace_metadata": trace_metadata,
        "created_at": message.created_at.isoformat() if message.created_at else None,
    }
