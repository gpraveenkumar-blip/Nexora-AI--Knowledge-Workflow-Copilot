"""Agent endpoints."""
from __future__ import annotations

from frontend.services.api_client import ApiClient


def agents(api: ApiClient) -> dict:
    return api.get("/agents")


def run(api: ApiClient, task: str, agent: str = "copilot",
        document_ids: list[str] | None = None,
        conversation_id: str | None = None) -> dict:
    payload = {"task": task, "agent": agent, "document_ids": document_ids or []}
    if conversation_id:
        payload["conversation_id"] = conversation_id
    return api.post("/agents/run", payload)


def execution(api: ApiClient, execution_id: str) -> dict:
    return api.get(f"/agents/{execution_id}")


def recent(api: ApiClient, limit: int = 25) -> dict:
    return api.get("/agents/history/recent", limit=limit)
