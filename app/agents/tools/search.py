"""Document search and knowledge-base search.

Both tools run the same hybrid retrieval as the chat endpoint, so an agent answer
and a chat answer cite the same evidence.  The difference is scope:
``search_documents`` is limited to the documents attached to the request,
``search_knowledge_base`` covers everything the caller owns.
"""
from __future__ import annotations

from typing import Any

from app.agents.registry import Tool, ToolContext
from app.services.knowledge_index import get_index


async def _search(context: ToolContext, query: str, top_k: int,
                  restrict_to_context: bool) -> dict[str, Any]:
    document_ids = context.document_ids if restrict_to_context else None
    hits = get_index().evidence(
        context.db,
        query,
        owner_id=context.user.id,
        document_ids=document_ids,
        is_admin=context.user.is_admin,
        final_k=top_k,
    )
    return {
        "query": query,
        "results": [
            {
                "source_number": number,
                "document_id": hit.chunk.document_id,
                "filename": hit.chunk.filename,
                "page": hit.chunk.page,
                "text": hit.chunk.text,
                "score": round(hit.score, 4),
            }
            for number, hit in enumerate(hits, start=1)
        ],
        "count": len(hits),
        "scope": "attached documents" if restrict_to_context else "entire knowledge base",
    }


async def _document_search(context: ToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
    return await _search(context, arguments["query"], arguments.get("top_k", 4), True)


async def _knowledge_search(context: ToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
    return await _search(context, arguments["query"], arguments.get("top_k", 5), False)


_SEARCH_SCHEMA = {
    "type": "object",
    "properties": {
        "query": {"type": "string", "description": "What to look for", "maxLength": 500},
        "top_k": {"type": "integer", "description": "How many passages (1-10)",
                  "minimum": 1, "maximum": 10},
    },
    "required": ["query"],
    "additionalProperties": False,
}

SEARCH_DOCUMENTS = Tool(
    name="search_documents",
    description=(
        "Semantic + keyword search inside the documents attached to this request. "
        "Returns passages with file name, page number and score. Always use this before "
        "stating a fact from a document."
    ),
    input_schema=_SEARCH_SCHEMA,
    output_schema={"type": "object", "properties": {"results": {"type": "array"}}},
    handler=_document_search,
    permissions=["read:documents"],
    risk_level="low",
)

KNOWLEDGE_SEARCH = Tool(
    name="search_knowledge_base",
    description=(
        "Search every document in the caller's knowledge base (not just the attached ones). "
        "Use when the attached documents do not contain the answer."
    ),
    input_schema=_SEARCH_SCHEMA,
    output_schema={"type": "object", "properties": {"results": {"type": "array"}}},
    handler=_knowledge_search,
    permissions=["read:knowledge_base"],
    risk_level="low",
)
