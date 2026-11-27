"""Workflow and approval endpoints."""
from __future__ import annotations

from frontend.services.api_client import ApiClient


def list_workflows(api: ApiClient, status: str = "") -> dict:
    return api.get("/workflows", status=status) if status else api.get("/workflows")


def pending(api: ApiClient) -> dict:
    return api.get("/workflows/pending")


def create(api: ApiClient, request: str, title: str = "",
           document_ids: list[str] | None = None) -> dict:
    return api.post("/workflows", {"request": request, "title": title,
                                   "document_ids": document_ids or []})


def detail(api: ApiClient, workflow_id: str) -> dict:
    return api.get(f"/workflows/{workflow_id}")


def approve(api: ApiClient, workflow_id: str, note: str = "") -> dict:
    return api.post(f"/workflows/{workflow_id}/approve", {"note": note})


def reject(api: ApiClient, workflow_id: str, reason: str) -> dict:
    return api.post(f"/workflows/{workflow_id}/reject", {"reason": reason})


def revise(api: ApiClient, workflow_id: str, feedback: str) -> dict:
    return api.post(f"/workflows/{workflow_id}/revise", {"feedback": feedback})


def resume(api: ApiClient, workflow_id: str) -> dict:
    return api.post(f"/workflows/{workflow_id}/resume")
