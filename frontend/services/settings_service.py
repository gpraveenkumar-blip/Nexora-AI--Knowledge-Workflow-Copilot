"""Settings endpoints."""
from __future__ import annotations

from frontend.services.api_client import ApiClient


def providers(api: ApiClient) -> dict:
    return api.get("/settings/providers")


def save_provider(api: ApiClient, provider: str, api_key: str | None = None,
                  model: str | None = None, base_url: str | None = None) -> dict:
    payload = {"provider": provider, "make_active": True}
    if api_key:
        payload["api_key"] = api_key
    if model:
        payload["model"] = model
    if base_url:
        payload["base_url"] = base_url
    return api.post("/settings/providers", payload)


def test_provider(api: ApiClient, provider: str, api_key: str | None = None,
                  model: str | None = None, base_url: str | None = None) -> dict:
    payload = {"provider": provider}
    if api_key:
        payload["api_key"] = api_key
    if model:
        payload["model"] = model
    if base_url:
        payload["base_url"] = base_url
    return api.request("POST", "/settings/providers/test", json_body=payload, timeout=90)


def rag(api: ApiClient) -> dict:
    return api.get("/settings/rag")


def update_rag(api: ApiClient, **values) -> dict:
    return api.post("/settings/rag", {k: v for k, v in values.items() if v is not None})


def system(api: ApiClient) -> dict:
    return api.get("/settings/system")


def appearance(api: ApiClient) -> dict:
    return api.get("/settings/appearance")


def set_appearance(api: ApiClient, theme: str) -> dict:
    return api.post("/settings/appearance", {"theme": theme})


def clear_data(
    api: ApiClient,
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
    return api.post(
        "/settings/clear-data",
        {
            "confirm": confirm,
            "clear_documents": clear_documents,
            "clear_chats": clear_chats,
            "clear_workflows": clear_workflows,
            "clear_agents": clear_agents,
            "clear_evaluations": clear_evaluations,
            "clear_observability": clear_observability,
            "clear_activity": clear_activity,
        },
    )
