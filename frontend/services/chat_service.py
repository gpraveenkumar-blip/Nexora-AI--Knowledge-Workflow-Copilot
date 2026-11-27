"""Chat and conversation endpoints, including streaming."""
from __future__ import annotations

from collections.abc import Iterator

from frontend.services.api_client import ApiClient


def ask(api: ApiClient, question: str, conversation_id: str | None = None,
        document_ids: list[str] | None = None, top_k: int | None = None) -> dict:
    payload = {"question": question, "conversation_id": conversation_id,
               "document_ids": document_ids or []}
    if top_k:
        payload["top_k"] = top_k
    return api.post("/chat/ask", payload)


def stream(api: ApiClient, question: str, conversation_id: str | None = None,
           document_id: str | None = None, top_k: int | None = None) -> Iterator[tuple[str, dict]]:
    params: dict[str, object] = {"question": question}
    if conversation_id:
        params["conversation_id"] = conversation_id
    if document_id:
        params["document_id"] = document_id
    if top_k:
        params["top_k"] = top_k
    return api.stream("/chat/stream", params)


def conversations(api: ApiClient, limit: int = 50) -> dict:
    return api.get("/chat/history", limit=limit)


def conversation(api: ApiClient, conversation_id: str) -> dict:
    return api.get(f"/chat/conversations/{conversation_id}")


def rename(api: ApiClient, conversation_id: str, title: str) -> dict:
    return api.patch(f"/chat/conversations/{conversation_id}", {"title": title})


def delete(api: ApiClient, conversation_id: str) -> dict:
    return api.delete(f"/chat/conversations/{conversation_id}")
