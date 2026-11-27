"""Tool registry endpoints."""
from __future__ import annotations

from frontend.services.api_client import ApiClient


def tools(api: ApiClient) -> dict:
    return api.get("/tools")


def executions(api: ApiClient, limit: int = 50) -> dict:
    return api.get("/tools/executions", limit=limit)
