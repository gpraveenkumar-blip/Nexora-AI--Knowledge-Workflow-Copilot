"""Summarise retrieved evidence with the configured model, citing sources.

This tool spends provider tokens, so it declares ``llm:generate`` and returns a
clear error when no provider is configured instead of inventing a summary.
"""
from __future__ import annotations

from typing import Any

from app.agents.registry import Tool, ToolContext
from app.core.config import settings
from app.core.errors import LLMNotConfiguredError
from app.llm.schemas import Message
from app.rag.prompts import REFUSAL_SENTENCE
from app.rag.retrieval import build_context
from app.services import llm_gateway
from app.services.knowledge_index import get_index

SUMMARY_SYSTEM = """You summarise documents for a busy reader.

Rules:
1. Use only the evidence provided. Never add outside facts.
2. Cite the evidence numbers you use, like [1].
3. Five bullet points at most, then a one-sentence takeaway.
4. If the evidence is too thin to summarise, reply exactly: "{refusal}"
"""


async def _handler(context: ToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
    focus = arguments.get("focus", "")
    document_ids = context.document_ids or ([arguments["document_id"]] if arguments.get("document_id") else [])
    query = focus or "main points, key facts, obligations and numbers"

    hits = get_index().evidence(
        context.db, query, owner_id=context.user.id,
        document_ids=document_ids or None, is_admin=context.user.is_admin, final_k=6,
    )
    if not hits:
        return {"summary": REFUSAL_SENTENCE, "citations": [], "insufficient_evidence": True}

    config = llm_gateway.resolve_config(context.db, context.user)
    if not config.configured:
        raise LLMNotConfiguredError(
            "Summarisation needs an LLM provider. Configure one in Settings → LLM configuration."
        )

    context_text = build_context(hits)
    messages = [
        Message(role="system", content=SUMMARY_SYSTEM.format(refusal=REFUSAL_SENTENCE)),
        Message(role="user", content=f"Focus: {focus or 'overall summary'}\n\nEvidence:\n{context_text}"),
    ]
    request = llm_gateway.build_request(messages, model=config.model,
                                        max_tokens=min(settings.max_output_tokens, 800))
    response = await llm_gateway.complete(
        context.db, context.user, request, operation="tool_document_summary", config=config
    )
    return {
        "summary": response.text,
        "citations": [
            {"source_number": number, "filename": hit.chunk.filename, "page": hit.chunk.page}
            for number, hit in enumerate(hits, start=1)
        ],
        "chunks_used": len(hits),
        "provider": response.provider,
        "model": response.model,
        "usage": response.usage.as_dict(),
    }


DOCUMENT_SUMMARY = Tool(
    name="summarize_documents",
    description=(
        "Produce a short, cited summary of the attached documents (or one document). "
        "Use it when the user asks what a document says, its key points or obligations."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "document_id": {"type": "string", "description": "Optional specific document id"},
            "focus": {"type": "string", "description": "Optional angle to emphasise",
                      "maxLength": 300},
        },
        "additionalProperties": False,
    },
    output_schema={
        "type": "object",
        "properties": {"summary": {"type": "string"}, "citations": {"type": "array"}},
    },
    handler=_handler,
    permissions=["read:documents", "llm:generate"],
    risk_level="low",
)
