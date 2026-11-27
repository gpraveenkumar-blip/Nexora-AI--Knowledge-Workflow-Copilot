"""Evaluation endpoints."""
from __future__ import annotations

from frontend.services.api_client import ApiClient


def report(api: ApiClient) -> dict:
    return api.get("/evaluation/report")


def run(api: ApiClient, use_llm_judge: bool = False, limit: int | None = None) -> dict:
    payload = {"use_llm_judge": use_llm_judge}
    if limit:
        payload["limit"] = limit
    return api.request("POST", "/evaluation/run", json_body=payload, timeout=600)


def dataset(api: ApiClient) -> dict:
    return api.get("/evaluation/dataset")


def gates(api: ApiClient) -> dict:
    return api.get("/evaluation/gates")
