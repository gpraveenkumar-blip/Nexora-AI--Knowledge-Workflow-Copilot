"""Settings: provider configuration, RAG tuning, appearance, system status.

Two rules enforced here:

* a stored API key is never returned — only ``masked_key`` and whether one exists;
* changing chunking or the embedding model marks documents as needing a re-index
  rather than silently mixing incompatible vectors.
"""
from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import DB, AdminUser, CurrentUser
from app.core.config import settings
from app.db.database import database_health
from app.rag.embeddings import embedding_status
from app.schemas.api import (
    AppearanceRequest,
    ClearDataRequest,
    ProviderSaveRequest,
    ProviderTestRequest,
    RagSettingsRequest,
)
from app.services import activity, llm_gateway, maintenance, provider_settings
from app.services.knowledge_index import get_index

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/providers", summary="Provider catalogue with the caller's configuration")
def providers(user: AdminUser, db: DB):
    return {
        "providers": provider_settings.list_configs(db, user),
        "active": provider_settings.public_provider_status(db, user),
        "note": (
            "API keys are stored encrypted and never returned. Leave the key field "
            "blank to keep the existing key."
        ),
    }


@router.post("/providers", summary="Save a provider configuration")
def save_provider(payload: ProviderSaveRequest, user: AdminUser, db: DB):
    saved = provider_settings.save_config(
        db, user, provider=payload.provider, api_key=payload.api_key,
        model=payload.model, base_url=payload.base_url, make_active=payload.make_active,
    )
    activity.log_activity(
        db, action="provider.configured", user=user, resource_type="provider",
        resource_id=payload.provider,
        summary=f"Configured {payload.provider} ({saved['model']})",
        details={"key_provided": bool(payload.api_key)},
    )
    return {"saved": saved, "active": provider_settings.public_provider_status(db, user)}


@router.post("/providers/test", summary="Test a provider with a real, minimal call")
async def test_provider(payload: ProviderTestRequest, user: AdminUser, db: DB):
    provider = provider_settings.build_provider_for_test(
        payload.provider, api_key=payload.api_key, model=payload.model,
        base_url=payload.base_url,
    )
    result = await llm_gateway.test_provider(provider)
    provider_settings.record_test_result(db, user, payload.provider, result["ok"], result["message"])
    activity.log_activity(
        db, action="provider.tested", user=user, resource_type="provider",
        resource_id=payload.provider,
        summary=f"Tested {payload.provider}: {'ok' if result['ok'] else 'failed'}",
        details={"latency_ms": result["latency_ms"]}, status="success" if result["ok"] else "error",
    )
    return result


@router.get("/rag", summary="Current retrieval configuration")
def rag_config(user: AdminUser):
    return {
        "chunk_size": settings.chunk_size,
        "chunk_overlap": settings.chunk_overlap,
        "retrieval_top_k": settings.retrieval_top_k,
        "final_top_k": settings.final_top_k,
        "enable_reranker": settings.enable_reranker,
        "min_score": settings.min_score,
        "rrf_k": settings.rrf_k,
        "embedding": embedding_status(),
        "index": get_index().status(),
    }


@router.post("/rag", summary="Update retrieval configuration for this process")
def update_rag(payload: RagSettingsRequest, user: AdminUser, db: DB):
    changed: dict = {}
    if payload.chunk_size is not None:
        if payload.chunk_overlap is not None and payload.chunk_overlap >= payload.chunk_size:
            from app.core.errors import ValidationError

            raise ValidationError("chunk_overlap must be smaller than chunk_size")
        settings.chunk_size = payload.chunk_size
        changed["chunk_size"] = payload.chunk_size
    if payload.chunk_overlap is not None:
        settings.chunk_overlap = payload.chunk_overlap
        changed["chunk_overlap"] = payload.chunk_overlap
    if payload.retrieval_top_k is not None:
        settings.retrieval_top_k = payload.retrieval_top_k
        changed["retrieval_top_k"] = payload.retrieval_top_k
    if payload.final_top_k is not None:
        settings.final_top_k = payload.final_top_k
        changed["final_top_k"] = payload.final_top_k
    if payload.enable_reranker is not None:
        settings.enable_reranker = payload.enable_reranker
        changed["enable_reranker"] = payload.enable_reranker
    if payload.min_score is not None:
        settings.min_score = payload.min_score
        changed["min_score"] = payload.min_score

    activity.log_activity(
        db, action="settings.updated", user=user, resource_type="rag",
        summary=f"RAG settings changed: {', '.join(changed) or 'nothing'}",
        details=changed,
    )
    return {
        "updated": changed,
        "note": (
            "These values apply to this process and are not written to .env. "
            "Set them in .env to make them permanent."
            if changed else "Nothing to change."
        ),
        "needs_reindex": any(key in changed for key in ("chunk_size", "chunk_overlap")),
    }


@router.get("/appearance", summary="The caller's appearance preference")
def get_appearance(user: CurrentUser):
    return {"theme": (user.preferences or {}).get("theme", "light")}


@router.post("/appearance", summary="Store the caller's appearance preference")
def set_appearance(payload: AppearanceRequest, user: CurrentUser, db: DB):
    preferences = dict(user.preferences or {})
    preferences["theme"] = payload.theme
    user.preferences = preferences
    db.add(user)
    db.commit()
    return {"theme": payload.theme}


@router.get("/system", summary="Backend, database, embedding and index health")
def system(user: AdminUser, db: DB):
    index = get_index().status()
    database = database_health()
    return {
        "backend": {"status": "ok", "environment": settings.environment,
                    "version": settings.app_version},
        "database": database,
        "embedding": embedding_status(),
        "vector_index": index,
        "llm": provider_settings.public_provider_status(db, user),
        "storage": {
            "upload_dir": str(settings.resolve(settings.upload_dir)),
            "index_dir": str(settings.resolve(settings.index_dir)),
            "max_upload_mb": settings.max_upload_mb,
        },
    }


@router.post("/clear-data", summary="Clear uploaded files, index and history (admin only)")
def clear_data(payload: ClearDataRequest, admin: AdminUser, db: DB):
    return maintenance.clear_workspace_data(
        db,
        admin,
        confirm=payload.confirm,
        clear_documents=payload.clear_documents,
        clear_chats=payload.clear_chats,
        clear_workflows=payload.clear_workflows,
        clear_agents=payload.clear_agents,
        clear_evaluations=payload.clear_evaluations,
        clear_observability=payload.clear_observability,
        clear_activity=payload.clear_activity,
    )
