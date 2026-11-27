"""Health and readiness.

``/health`` describes what this process can actually do — which vector backend,
which embedder, whether a provider key is configured — without ever revealing a
secret.  ``/ready`` is the probe a load balancer or container orchestrator uses:
it fails when the database is unreachable, because then nothing else works.
"""
from __future__ import annotations

from fastapi import APIRouter, Response, status
from sqlalchemy.orm import Session

from app.agents.graph import engine_name
from app.agents.registry import registry
from app.core.config import settings
from app.core.rate_limit import limiter
from app.db.database import SessionLocal, database_health
from app.rag.embeddings import embedding_status
from app.rag.retrieval import retrieval_health
from app.rag.vector_store import backend_name
from app.services.knowledge_index import get_index
from app.services.provider_settings import public_provider_status

router = APIRouter(tags=["health"])


def _llm_status() -> dict:
    db: Session = SessionLocal()
    try:
        return public_provider_status(db, None)
    finally:
        db.close()


@router.get("/health", summary="Liveness and capability report")
def health() -> dict:
    database = database_health()
    provider = _llm_status()
    index = get_index().status()

    components = {
        "database": database,
        "llm": provider,
        "embeddings": embedding_status(),
        "vector_index": {
            "backend": backend_name(),
            "chunks": index["chunks"],
            "dimension": index["dimension"],
            "loaded": index["loaded"],
        },
        "retrieval": retrieval_health(),
        "agent_engine": engine_name(),
        "tools": len(registry.all()),
    }

    degraded = []
    if not database.get("ok"):
        degraded.append("database unreachable")
    if not provider.get("configured"):
        degraded.append("no LLM provider configured: answers cannot be generated")
    if embedding_status()["provider"] == "hashing":
        degraded.append("embeddings use the deterministic hashing fallback")

    return {
        "status": "degraded" if degraded else "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "environment": settings.environment,
        "components": components,
        "notes": degraded,
    }


@router.get("/ready", summary="Readiness probe")
def ready(response: Response) -> dict:
    database = database_health()
    if not database.get("ok"):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"ready": False, "reason": "database unavailable", "database": database}
    return {"ready": True, "database": database["dialect"]}


@router.get("/system/status", summary="System status for the Settings page")
def system_status() -> dict:
    database = database_health()
    index = get_index().status()
    return {
        "app": {"name": settings.app_name, "version": settings.app_version,
                "environment": settings.environment},
        "database": database,
        "embedding": embedding_status(),
        "vector_index": index,
        "retrieval": retrieval_health(),
        "agent_engine": engine_name(),
        "auth": {"enabled": settings.auth_enabled, "algorithm": settings.jwt_algorithm,
                 "access_token_minutes": settings.access_token_expire_minutes},
        "rate_limit": {"per_minute": limiter.limit},
        "storage": {"upload_dir": str(settings.resolve(settings.upload_dir)),
                    "index_dir": str(settings.resolve(settings.index_dir)),
                    "max_upload_mb": settings.max_upload_mb},
    }
