"""Retrieval inspection."""
from __future__ import annotations

from frontend.services.api_client import ApiClient


def search(api: ApiClient, query: str, document_ids: list[str] | None = None,
           top_k: int = 10, rerank: bool | None = None) -> dict:
    payload = {"query": query, "document_ids": document_ids or [], "top_k": top_k}
    if rerank is not None:
        payload["rerank"] = rerank
    return api.post("/search", payload)
