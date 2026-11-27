"""Embeddings, the vector store, BM25 and hybrid retrieval."""
from __future__ import annotations

import numpy as np
import pytest

from app.core.errors import ValidationError
from app.rag.embeddings import (
    EmbeddingCache,
    HashingEmbeddings,
    build_embedding_provider,
    embed_with_cache,
    set_embedding_provider,
)
from app.rag.retrieval import (
    BM25Index,
    ChunkRecord,
    Hit,
    build_context,
    citations_from_hits,
    hybrid_retrieve,
    reciprocal_rank_fusion,
    rerank,
    select_evidence,
)
from app.rag.vector_store import HAS_FAISS, VectorStore


def records(texts: list[str]) -> list[ChunkRecord]:
    return [
        ChunkRecord(chunk_id=f"c{index}", document_id=f"doc{index % 2}", filename="f.pdf",
                    page=index + 1, chunk_index=index, text=text, owner_id="u1")
        for index, text in enumerate(texts)
    ]


# --------------------------------------------------------------- embeddings
def test_hashing_embeddings_are_deterministic_and_normalised():
    provider = HashingEmbeddings(dim=64)
    first = provider.embed_documents(["remote work policy", "annual leave"])
    second = provider.embed_documents(["remote work policy", "annual leave"])
    assert first.shape == (2, 64)
    assert np.allclose(first, second)
    assert np.allclose(np.linalg.norm(first, axis=1), 1.0, atol=1e-5)


def test_query_and_documents_share_a_space():
    provider = HashingEmbeddings(dim=64)
    query = provider.embed_query("annual leave days")
    documents = provider.embed_documents(["annual leave is 24 days", "laptops are replaced"])
    scores = documents @ query
    assert scores[0] > scores[1]


def test_fingerprint_changes_with_model_or_dimension():
    assert HashingEmbeddings(dim=64).fingerprint != HashingEmbeddings(dim=128).fingerprint
    assert HashingEmbeddings(model="a").fingerprint != HashingEmbeddings(model="b").fingerprint


def test_dimension_mismatch_is_rejected():
    provider = HashingEmbeddings(dim=32)
    with pytest.raises(ValidationError):
        provider._validate(np.zeros((2, 16), dtype="float32"), 2)


def test_embedding_cache_avoids_recomputation(tmp_path):
    cache = EmbeddingCache(tmp_path)
    provider = HashingEmbeddings(dim=16)
    fingerprint = provider.fingerprint
    assert cache.get(fingerprint, "hello") is None
    cache.put(fingerprint, "hello", np.ones(16, dtype="float32"))
    assert cache.get(fingerprint, "hello") is not None
    assert cache.stats()["hits"] == 1


def test_embed_with_cache_uses_the_cache_on_second_call():
    set_embedding_provider(HashingEmbeddings(dim=32))
    try:
        texts = ["alpha beta", "gamma delta"]
        first = embed_with_cache(texts)
        second = embed_with_cache(texts)
        assert np.allclose(first, second)
    finally:
        set_embedding_provider(None)


def test_provider_factory_falls_back_to_hashing(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "embedding_provider", "auto")
    monkeypatch.setattr(settings, "embedding_api_key", "")
    provider = build_embedding_provider()
    assert provider.name in {"hashing", "sentence_transformers"}


def test_unknown_embedding_provider_is_a_configuration_error(monkeypatch):
    from app.core.config import settings
    from app.core.errors import ConfigurationError

    monkeypatch.setattr(settings, "embedding_provider", "nonsense")
    with pytest.raises(ConfigurationError):
        build_embedding_provider()


# ------------------------------------------------------------- vector store
@pytest.mark.parametrize("prefer_faiss", [True, False])
def test_vector_store_returns_nearest_neighbour(prefer_faiss):
    store = VectorStore(dim=4, prefer_faiss=prefer_faiss)
    vectors = np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0.9, 0.1, 0, 0]], dtype="float32")
    store.build(vectors, ["a", "b", "c"])
    hits = store.search(np.array([1, 0, 0, 0], dtype="float32"), k=2)
    assert len(hits) == 2
    assert store.chunk_ids[hits[0][0]] == "a"
    assert hits[0][1] > hits[1][1]


def test_vector_store_filters_by_allowed_positions():
    store = VectorStore(dim=4)
    store.build(np.eye(4, dtype="float32"), ["a", "b", "c", "d"])
    hits = store.search(np.array([1, 0, 0, 0], dtype="float32"), k=3, allowed_positions={2, 3})
    assert {position for position, _ in hits} <= {2, 3}


def test_vector_store_rejects_dimension_mismatch():
    store = VectorStore(dim=4)
    with pytest.raises(ValidationError):
        store.build(np.zeros((2, 8), dtype="float32"), ["a", "b"])


def test_vector_store_persists_and_reloads(tmp_path):
    store = VectorStore(dim=4)
    store.build(np.eye(4, dtype="float32")[:3], ["a", "b", "c"])
    store.save(tmp_path, "fingerprint-1")

    fresh = VectorStore(dim=4)
    assert fresh.load(tmp_path, "fingerprint-1") is True
    assert fresh.chunk_ids == ["a", "b", "c"]


def test_vector_store_refuses_a_stale_fingerprint(tmp_path):
    store = VectorStore(dim=4)
    store.build(np.eye(4, dtype="float32")[:2], ["a", "b"])
    store.save(tmp_path, "old-fingerprint")
    fresh = VectorStore(dim=4)
    assert fresh.load(tmp_path, "new-fingerprint") is False


def test_backend_is_reported_honestly():
    assert VectorStore(dim=4).backend in {"faiss", "numpy"}
    if HAS_FAISS:
        assert VectorStore(dim=4).backend == "faiss"


# -------------------------------------------------------------------- BM25
def test_bm25_ranks_keyword_matches():
    index = BM25Index(["annual leave is 24 days", "laptops are replaced after three years"])
    ranked = index.rank("annual leave", k=2)
    assert ranked
    assert ranked[0][0] == 0


def test_bm25_ignores_documents_with_no_match():
    index = BM25Index(["completely unrelated text about cats"])
    assert index.rank("annual leave", k=3) == []


def test_bm25_respects_allowed_positions():
    index = BM25Index(["leave policy", "leave policy again"])
    ranked = index.rank("leave", k=2, allowed={1})
    assert [position for position, _ in ranked] == [1]


# ------------------------------------------------------------------- fusion
def test_rrf_favours_documents_found_by_both_retrievers():
    fused = reciprocal_rank_fusion([[0, 1, 2], [1, 3]])
    assert max(fused, key=fused.get) == 1


def test_rrf_score_decreases_with_rank():
    fused = reciprocal_rank_fusion([[0, 1, 2]], k=60)
    assert fused[0] > fused[1] > fused[2]


# ---------------------------------------------------------------- hybrid
def test_hybrid_retrieval_returns_component_scores():
    chunks = records(["annual leave is 24 days per year",
                      "laptops are replaced after three years",
                      "remote work is allowed three days a week"])
    provider = HashingEmbeddings(dim=64)
    store = VectorStore(dim=64)
    store.build(provider.embed_documents([chunk.text for chunk in chunks]),
                [chunk.chunk_id for chunk in chunks])

    hits = hybrid_retrieve(
        "annual leave", chunks, embed_query=provider.embed_query,
        vector_store=store, bm25=BM25Index([chunk.text for chunk in chunks]), top_k=3,
    )
    assert hits
    assert hits[0].chunk.text.startswith("annual leave")
    assert hits[0].fused_score > 0
    payload = hits[0].as_dict()
    for key in ("dense_score", "sparse_score", "fused_score", "page", "filename"):
        assert key in payload


def test_select_evidence_applies_the_score_floor():
    chunks = records(["weak match", "strong match"])
    hits = [Hit(chunk=chunks[0], dense_score=0.01), Hit(chunk=chunks[1], dense_score=0.9)]
    kept = select_evidence("match", hits, minimum=0.25)
    assert len(kept) == 1 and kept[0].dense_score == 0.9


def test_select_evidence_can_require_lexical_overlap():
    chunks = records(["totally different words", "the leave policy is generous"])
    hits = [Hit(chunk=chunks[0], dense_score=0.9), Hit(chunk=chunks[1], dense_score=0.8)]
    kept = select_evidence("leave policy", hits, minimum=0.0, require_lexical_overlap=True)
    assert len(kept) == 1
    assert "leave" in kept[0].chunk.text


def test_context_and_citations_are_built_from_hits():
    chunks = records(["first passage", "second passage", "third passage"])
    hits = [Hit(chunk=chunks[0], dense_score=0.9), Hit(chunk=chunks[1], dense_score=0.8)]
    context = build_context(hits)
    assert "[1]" in context and "[2]" in context
    assert "page: 1" in context

    citations = citations_from_hits(hits)
    assert len(citations) == 2
    assert citations[0]["source_number"] == 1
    assert citations[0]["filename"] == "f.pdf"


def test_rerank_reorders_and_reports_a_score():
    chunks = records(["annual leave is twenty four days", "cats are unrelated to this question"])
    hits = [Hit(chunk=chunks[1], dense_score=0.9), Hit(chunk=chunks[0], dense_score=0.5)]
    reranked = rerank("how much annual leave", hits)
    assert reranked[0].rerank_score is not None
    assert "annual leave" in reranked[0].chunk.text
