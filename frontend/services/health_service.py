"""Health, overview and observability."""
from __future__ import annotations

from frontend.services.api_client import ApiClient


def health(api: ApiClient) -> dict:
    return api.get("/health")


def overview(api: ApiClient) -> dict:
    return api.get("/overview")


def activity(api: ApiClient, limit: int = 50) -> dict:
    return api.get("/activity", limit=limit)


def metrics(api: ApiClient, days: int = 30) -> dict:
    return api.get("/observability/metrics", days=days)


def traces(api: ApiClient, limit: int = 200) -> dict:
    return api.get("/observability/traces", limit=limit)


def pipeline_traces(api: ApiClient, limit: int = 50) -> dict:
    return api.get("/observability/pipeline-traces", limit=limit)


def failures(api: ApiClient, limit: int = 20) -> dict:
    return api.get("/observability/failures", limit=limit)
