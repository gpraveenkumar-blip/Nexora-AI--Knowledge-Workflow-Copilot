"""Observability: usage, cost, latency, failures, spans, and pipeline traces.

Every number here comes from the ``llm_usage`` table or the trace files.  When
there is no data the endpoint says so instead of showing zeros dressed up as a
dashboard.
"""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.agents.graph import engine_name
from app.api.deps import DB, AdminUser
from app.core.config import settings
from app.observability.tracing import read_pipeline_traces, trace_summary
from app.services import usage as usage_service

router = APIRouter(prefix="/observability", tags=["observability"])


@router.get("/metrics", summary="Token, cost, latency and error metrics")
def metrics(user: AdminUser, db: DB, days: int = Query(default=30, ge=1, le=365)):
    summary = usage_service.usage_summary(db, user, days=days)
    by_provider = usage_service.usage_by_provider(db, user, days=days)
    timeline = usage_service.usage_timeline(db, user, days=min(days, 60))

    summary.update({
        "providers": by_provider,
        "timeline": timeline,
        "active_provider": settings.llm_provider,
        "agent_engine": engine_name(),
        "has_data": summary["requests"] > 0,
        "note": (
            "No model calls recorded in this window yet."
            if summary["requests"] == 0
            else "Aggregated from recorded model calls."
        ),
    })
    return summary


@router.get("/traces", summary="Recent request traces and span timings")
def traces(user: AdminUser, limit: int = Query(default=200, ge=1, le=1000)):
    return trace_summary(limit=limit)


@router.get("/pipeline-traces", summary="Recent structured RAG & Agent pipeline traces")
def pipeline_traces(user: AdminUser, limit: int = Query(default=50, ge=1, le=200)):
    items = read_pipeline_traces(limit=limit)
    return {"traces": items, "count": len(items)}


@router.get("/failures", summary="Recent failed model calls")
def failures(user: AdminUser, db: DB, limit: int = Query(default=20, ge=1, le=100)):
    return {"failures": usage_service.recent_failures(db, user, limit=limit)}
