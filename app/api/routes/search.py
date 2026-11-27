"""Retrieval inspection for the Search Explorer.

This endpoint exists so retrieval can be *seen*: it returns the dense ranking, the
BM25 ranking, the fused ranking and the reranked ordering side by side, with each
component's score.  It is read-only and scoped to the caller's documents.
"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import DB, AdminUser
from app.core.config import settings
from app.rag.embeddings import get_embedding_provider
from app.rag.retrieval import dense_rank, hybrid_retrieve, reciprocal_rank_fusion, rerank
from app.services.knowledge_index import get_index

router = APIRouter(prefix="/search", tags=["search"])


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    document_ids: list[str] = Field(default_factory=list, max_length=20)
    top_k: int = Field(default=10, ge=1, le=50)
    rerank: bool | None = None


@router.post("", summary="Run semantic, keyword, hybrid and reranked retrieval")
def search(payload: SearchRequest, user: AdminUser, db: DB):
    index = get_index()
    index.ensure_loaded(db)
    allowed = index.allowed_positions(user.id, payload.document_ids or None, user.is_admin)
    provider = get_embedding_provider()

    if index.store is None or not index.chunks or not allowed:
        return {
            "query": payload.query,
            "chunks_in_scope": len(allowed),
            "semantic": [], "keyword": [], "hybrid": [], "reranked": [],
            "note": "No indexed documents are in scope. Upload a PDF first.",
        }

    dense_pairs = dense_rank(provider.embed_query, index.store, payload.query,
                             payload.top_k, allowed)
    sparse_pairs = index.bm25.rank(payload.query, payload.top_k, allowed)
    fused = reciprocal_rank_fusion(
        [[position for position, _ in dense_pairs], [position for position, _ in sparse_pairs]],
        settings.rrf_k,
    )
    hybrid_hits = hybrid_retrieve(
        payload.query, index.chunks, embed_query=provider.embed_query,
        vector_store=index.store, bm25=index.bm25, top_k=payload.top_k, allowed=allowed,
    )

    def describe(position: int, score: float, kind: str) -> dict:
        chunk = index.chunks[position]
        return {
            "chunk_id": chunk.chunk_id,
            "document_id": chunk.document_id,
            "filename": chunk.filename,
            "page": chunk.page,
            "chunk_index": chunk.chunk_index,
            "text": chunk.text,
            "preview": chunk.text[:400],
            "score": round(score, 4),
            "score_kind": kind,
        }

    should_rerank = settings.enable_reranker if payload.rerank is None else payload.rerank
    reranked: list[dict] = []
    if should_rerank and hybrid_hits:
        for hit in rerank(payload.query, hybrid_hits):
            reranked.append({
                **hit.as_dict(),
                "rerank_label": __import__("app.rag.retrieval", fromlist=["reranker_label"]).reranker_label(),
            })

    return {
        "query": payload.query,
        "chunks_in_scope": len(allowed),
        "semantic": [describe(position, score, "cosine") for position, score in dense_pairs],
        "keyword": [describe(position, score, "bm25") for position, score in sparse_pairs],
        "hybrid": [hit.as_dict() for hit in hybrid_hits],
        "reranked": reranked,
        "fusion": {"method": "reciprocal_rank_fusion", "k": settings.rrf_k,
                   "fused_candidates": len(fused)},
        "config": {
            "retrieval_top_k": settings.retrieval_top_k,
            "final_top_k": settings.final_top_k,
            "min_score": settings.min_score,
            "reranker_enabled": should_rerank,
            "embedding": provider.fingerprint,
        },
    }
