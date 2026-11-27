"""Chat: grounded answers, streaming, and conversation management.

``POST /chat/ask`` and ``GET /chat/stream`` share the same retrieval, citation,
follow-up recommendation, and pipeline trace metadata code so a streamed answer
can never differ from a blocking one.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from app.api.deps import DB, CurrentUser
from app.core.logging import get_logger
from app.db.models import User
from app.rag import generator
from app.schemas.api import (
    ChatRequestModel,
    ChatResponse,
    ConversationDetail,
    ConversationSummary,
    RenameConversationRequest,
)
from app.services import activity, conversations
from app.services.provider_settings import active_config

logger = get_logger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


def _persist_turn(db, user: User, payload: ChatRequestModel, result: dict):
    config = active_config(db, user)
    conversation = conversations.ensure_conversation(
        db, user, payload.conversation_id,
        question=payload.question,
        document_id=payload.document_ids[0] if payload.document_ids else None,
        provider=result.get("provider") or config.provider,
        model=result.get("model") or config.model,
    )
    conversations.add_message(db, conversation, role="user", content=payload.question)
    usage = result.get("usage") or {}
    trace_meta = result.get("trace_metadata") or {}
    message = conversations.add_message(
        db, conversation,
        role="assistant",
        content=result["answer"],
        citations=result.get("citations", []),
        provider=result.get("provider", ""),
        model=result.get("model", ""),
        input_tokens=int(usage.get("input_tokens", 0) or 0),
        output_tokens=int(usage.get("output_tokens", 0) or 0),
        cost_usd=float(usage.get("cost_usd", 0.0) or 0.0),
        latency_ms=float(result.get("latency_ms", 0.0) or 0.0),
        chunk_count=int(result.get("chunks_retrieved", 0) or 0),
        refused=bool(result.get("refused")),
        generation_mode=result.get("generation_mode", ""),
        prompt_version=result.get("prompt_version", ""),
        trace_id=str(trace_meta.get("trace_id") or ""),
    )
    activity.log_activity(
        db,
        action="chat.refused" if result.get("refused") else "chat.answered",
        user=user, resource_type="conversation", resource_id=conversation.id,
        summary=result["answer"][:200],
        details={"chunks": result.get("chunks_retrieved", 0),
                 "generation_mode": result.get("generation_mode", ""),
                 "provider": result.get("provider", ""),
                 "latency_ms": result.get("latency_ms", 0),
                 "trace_id": trace_meta.get("trace_id", "")},
    )
    return conversation, message


@router.post("/ask", response_model=ChatResponse, summary="Ask a grounded question")
async def ask(payload: ChatRequestModel, user: CurrentUser, db: DB):
    history = []
    if payload.conversation_id:
        conversation = conversations.get_conversation(db, user, payload.conversation_id)
        history = conversations.history_messages(db, conversation)

    config = active_config(db, user)
    if payload.provider or payload.model:
        from app.llm.factory import resolve_provider_name
        from app.llm.registry import get_spec

        provider = resolve_provider_name(payload.provider or config.provider)
        config = type(config)(
            provider=provider,
            model=payload.model or get_spec(provider).default_model,
            base_url=get_spec(provider).base_url,
            api_key=config.api_key if provider == config.provider else "",
            source=config.source,
        )

    result = await generator.answer_question(
        db, user, payload.question,
        document_ids=payload.document_ids or None,
        history=history,
        top_k=payload.top_k,
        config=config,
    )
    conversation, message = _persist_turn(db, user, payload, result)

    response_payload = {
        "conversation_id": conversation.id,
        "message_id": message.id,
        "answer": result["answer"],
        "refused": result["refused"],
        "refusal_reason": result.get("refusal_reason", ""),
        "citations": result["citations"],
        "sources": result["sources"],
        "recommended_questions": result["recommended_questions"],
        # Provenance is not privileged information: every caller must be able to
        # see whether the text came from a model or from the extractive fallback.
        "generation_mode": result.get("generation_mode", ""),
        "generation_note": result.get("generation_note", ""),
    }
    if user.is_admin:
        for key in (
            "chunks_retrieved",
            "provider", "model", "usage", "latency_ms",
            "prompt_version", "citation_check", "trace_metadata",
        ):
            response_payload[key] = result[key]
    return response_payload


@router.get("/stream", summary="Ask a question and stream the answer as SSE")
async def stream(
    user: CurrentUser,
    db: DB,
    question: str = Query(..., min_length=1, max_length=4000),
    conversation_id: str | None = Query(default=None),
    document_id: str | None = Query(default=None),
    top_k: int | None = Query(default=None, ge=1, le=20),
):
    """Server-sent events: ``sources``, then ``token`` frames, then ``done``."""
    history = []
    if conversation_id:
        conversation = conversations.get_conversation(db, user, conversation_id)
        history = conversations.history_messages(db, conversation)

    document_ids = [document_id] if document_id else None

    async def event_stream():
        final: dict = {}
        try:
            async for frame in generator.stream_answer(
                db, user, question, document_ids=document_ids, history=history, top_k=top_k
            ):
                if frame["event"] == "done":
                    final = frame["data"]
                    if not user.is_admin:
                        public_done = {
                            k: v for k, v in final.items()
                            if k in ("answer", "citations", "refused", "refusal_reason",
                                     "recommended_questions", "generation_mode", "generation_note")
                        }
                        yield f"event: done\ndata: {json.dumps(public_done, default=str)}\n\n"
                        continue
                yield f"event: {frame['event']}\ndata: {json.dumps(frame['data'], default=str)}\n\n"
        except Exception as exc:
            logger.exception("Streaming chat failed")
            yield ("event: error\ndata: "
                   + json.dumps({"message": str(exc)[:300],
                                 "code": getattr(exc, "code", "stream_error")})
                   + "\n\n")
            return

        if final.get("answer"):
            payload = ChatRequestModel(question=question, conversation_id=conversation_id,
                                       document_ids=document_ids or [])
            result = {
                "answer": final.get("answer", ""),
                "citations": final.get("citations", []),
                "provider": final.get("provider", ""),
                "model": final.get("model", ""),
                "usage": final.get("usage", {}),
                "latency_ms": final.get("latency_ms", 0.0),
                "chunks_retrieved": final.get("chunks_retrieved", 0),
                "refused": bool(final.get("refused", False)),
                "generation_mode": final.get("generation_mode", ""),
                "prompt_version": final.get("prompt_version", ""),
                "trace_metadata": final.get("trace_metadata", {}),
                "recommended_questions": final.get("recommended_questions", []),
            }
            try:
                conversation, message = _persist_turn(db, user, payload, result)
                yield (f"event: saved\ndata: {json.dumps({'conversation_id': conversation.id, 'message_id': message.id})}\n\n")
            except Exception as exc:
                logger.warning("Could not persist streamed turn: %s", exc)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ------------------------------------------------------------ conversations
@router.get("/history", summary="Recent conversations")
def history(user: CurrentUser, db: DB, limit: int = Query(default=50, ge=1, le=200)):
    rows = conversations.list_conversations(db, user, limit=limit)
    return {"conversations": [conversations.serialise_conversation(row) for row in rows]}


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail,
            summary="One conversation with its messages")
def get_conversation(conversation_id: str, user: CurrentUser, db: DB):
    conversation = conversations.get_conversation(db, user, conversation_id)
    messages = conversations.conversation_messages(db, conversation)
    serialised_messages = [conversations.serialise_message(row) for row in messages]
    if not user.is_admin:
        for msg in serialised_messages:
            msg["provider"] = ""
            msg["model"] = ""
            msg["input_tokens"] = 0
            msg["output_tokens"] = 0
            msg["cost_usd"] = 0.0
            msg["latency_ms"] = 0.0
            msg["chunk_count"] = 0
            # generation_mode stays: it is how a user sees that an answer came from
            # the extractive fallback rather than from a model.
            msg["trace_id"] = ""
            msg["trace_metadata"] = {}
    return {
        "conversation": conversations.serialise_conversation(conversation),
        "messages": serialised_messages,
    }


@router.patch("/conversations/{conversation_id}", response_model=ConversationSummary,
              summary="Rename a conversation")
def rename_conversation(conversation_id: str, payload: RenameConversationRequest,
                        user: CurrentUser, db: DB):
    conversation = conversations.rename_conversation(db, user, conversation_id, payload.title)
    return conversations.serialise_conversation(conversation)


@router.delete("/conversations/{conversation_id}", summary="Delete a conversation")
def delete_conversation(conversation_id: str, user: CurrentUser, db: DB):
    conversations.delete_conversation(db, user, conversation_id)
    return {"deleted": True, "conversation_id": conversation_id}
