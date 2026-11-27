"""Document endpoints."""
from __future__ import annotations

from frontend.services.api_client import ApiClient


def list_documents(api: ApiClient, **filters) -> dict:
    return api.get("/documents", **{k: v for k, v in filters.items() if v not in (None, "")})


def upload(api: ApiClient, files: list[tuple[str, bytes, str]]) -> dict:
    return api.upload("/documents/upload", files)


def detail(api: ApiClient, document_id: str) -> dict:
    return api.get(f"/documents/{document_id}")


def delete(api: ApiClient, document_id: str) -> dict:
    return api.delete(f"/documents/{document_id}")


def reindex(api: ApiClient, document_id: str) -> dict:
    return api.post(f"/documents/{document_id}/reindex")


def needs_reindex(api: ApiClient) -> dict:
    return api.get("/documents/needs-reindex")
