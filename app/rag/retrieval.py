"""Hybrid retrieval: BM25 + dense, fused by rank, then optionally reranked.

Why rank fusion and not score addition: BM25 scores are unbounded and cosine
scores live in [-1, 1].  Adding them would let whichever scale happens to be
larger decide the ranking.  Reciprocal Rank Fusion only uses *position*, so the
two retrievers contribute comparably.  Every component score is kept and
returned, so the Search Explorer can show exactly why a chunk surfaced.
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from app.core.config import settings
from app.core.text import content_words, lexical_overlap, truncate

try:
    from rank_bm25 import BM25Okapi

    HAS_BM25 = True
except Exception:  # pragma: no cover
    BM25Okapi = None  # type: ignore
    HAS_BM25 = False

_TOKEN = re.compile(r"[a-z0-9]+")


@dataclass
class ChunkRecord:
    """One indexed unit of text, with everything a citation needs."""

    chunk_id: str
    document_id: str
    filename: str
    page: int
    chunk_index: int
    text: str
    owner_id: str = ""

    def as_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "filename": self.filename,
            "page": self.page,
            "chunk_index": self.chunk_index,
            "text": self.text,
            "owner_id": self.owner_id,
        }


@dataclass
class Hit:
    chunk: ChunkRecord
    dense_score: float = 0.0
    sparse_score: float = 0.0
    fused_score: float = 0.0
    rerank_score: float | None = None
    dense_rank: int | None = None
    sparse_rank: int | None = None

    @property
    def score(self) -> float:
        if self.rerank_score is not None:
            return self.rerank_score
        return self.dense_score

    def as_dict(self, preview_chars: int = 600) -> dict:
        return {
            "chunk_id": self.chunk.chunk_id,
            "document_id": self.chunk.document_id,
            "filename": self.chunk.filename,
            "page": self.chunk.page,
            "chunk_index": self.chunk.chunk_index,
            "text": self.chunk.text,
            "preview": truncate(self.chunk.text, preview_chars),
            "dense_score": round(self.dense_score, 4),
            "sparse_score": round(self.sparse_score, 4),
            "fused_score": round(self.fused_score, 5),
            "rerank_score": round(self.rerank_score, 4) if self.rerank_score is not None else None,
            "dense_rank": self.dense_rank,
            "sparse_rank": self.sparse_rank,
        }


def _tokenise(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


class BM25Index:
    """Thin wrapper so the rest of the code never imports rank_bm25 directly."""

    def __init__(self, texts: list[str]) -> None:
        self.corpus = [_tokenise(text) for text in texts]
        self._bm25 = BM25Okapi(self.corpus) if (HAS_BM25 and self.corpus) else None

    def scores(self, query: str) -> np.ndarray:
        if not self.corpus:
            return np.zeros(0, dtype="float32")
        tokens = _tokenise(query)
        if self._bm25 is not None:
            return np.asarray(self._bm25.get_scores(tokens), dtype="float32")
        # Fallback: plain term frequency overlap. Labelled in /health.
        query_terms = set(tokens)
        return np.asarray(
            [sum(1 for token in doc if token in query_terms) / (len(doc) + 1) for doc in self.corpus],
            dtype="float32",
        )

    def _term_frequency(self, query: str) -> np.ndarray:
        terms = set(_tokenise(query))
        return np.asarray(
            [sum(1 for token in doc if token in terms) / (len(doc) + 1) for doc in self.corpus],
            dtype="float32",
        )

    def rank(self, query: str, k: int, allowed: set[int] | None = None) -> list[tuple[int, float]]:
        scores = self.scores(query)
        if scores.size == 0:
            return []
        if float(np.max(scores)) <= 0.0:
            # BM25's IDF collapses to zero on very small corpora (a term present in
            # half the documents scores 0). Fall back to term frequency so a
            # two-document index still ranks sensibly.
            scores = self._term_frequency(query)
        order = np.argsort(scores)[::-1]
        output: list[tuple[int, float]] = []
        for position in order:
            index = int(position)
            if allowed is not None and index not in allowed:
                continue
            if scores[index] <= 0:
                continue
            output.append((index, float(scores[index])))
            if len(output) >= k:
                break
        return output


def reciprocal_rank_fusion(rankings: list[list[int]], k: int = 60) -> dict[int, float]:
    """RRF: score(d) = Σ 1 / (k + rank_i(d))."""
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, position in enumerate(ranking, start=1):
            fused[position] = fused.get(position, 0.0) + 1.0 / (k + rank)
    return fused


def dense_rank(embed_query: Callable[[str], np.ndarray], store, query: str, k: int,
               allowed: set[int] | None = None) -> list[tuple[int, float]]:
    vector = embed_query(query)
    return store.search(vector, k, allowed_positions=allowed)


def hybrid_retrieve(
    query: str,
    chunks: list[ChunkRecord],
    *,
    embed_query: Callable[[str], np.ndarray],
    vector_store,
    bm25: BM25Index,
    dense_k: int | None = None,
    sparse_k: int | None = None,
    top_k: int | None = None,
    allowed: set[int] | None = None,
) -> list[Hit]:
    """Run both retrievers, fuse, and return every candidate with its component scores."""
    dense_k = dense_k or settings.retrieval_top_k
    sparse_k = sparse_k or settings.retrieval_top_k
    top_k = top_k or settings.retrieval_top_k

    dense_pairs = dense_rank(embed_query, vector_store, query, dense_k, allowed)
    sparse_pairs = bm25.rank(query, sparse_k, allowed)

    dense_map = dict(dense_pairs)
    sparse_map = dict(sparse_pairs)
    dense_order = [position for position, _ in dense_pairs]
    sparse_order = [position for position, _ in sparse_pairs]

    fused = reciprocal_rank_fusion([dense_order, sparse_order], settings.rrf_k)
    # A chunk found by only one retriever still gets its fused score.
    for position in set(dense_order) | set(sparse_order):
        fused.setdefault(position, 0.0)

    hits: list[Hit] = []
    for position, fused_score in fused.items():
        if position < 0 or position >= len(chunks):
            continue
        hits.append(
            Hit(
                chunk=chunks[position],
                dense_score=dense_map.get(position, 0.0),
                sparse_score=sparse_map.get(position, 0.0),
                fused_score=fused_score,
                dense_rank=dense_order.index(position) + 1 if position in dense_map else None,
                sparse_rank=sparse_order.index(position) + 1 if position in sparse_map else None,
            )
        )

    hits.sort(key=lambda hit: (hit.fused_score, hit.dense_score), reverse=True)
    return hits[:top_k]


def select_evidence(
    query: str,
    hits: list[Hit],
    *,
    minimum: float | None = None,
    require_lexical_overlap: bool = False,
) -> list[Hit]:
    """Apply the relevance floor that decides whether we answer or refuse.

    The floor is a cosine score.  With a weak embedder (feature hashing) a score
    floor alone is not trustworthy, so an additional lexical check is applied —
    at least one content word from the question must appear in the passage.
    """
    floor = settings.min_score if minimum is None else minimum
    kept: list[Hit] = []
    for hit in hits:
        if hit.dense_score < floor:
            continue
        if require_lexical_overlap and lexical_overlap(query, hit.chunk.text) <= 0.0:
            continue
        kept.append(hit)
    return kept


def rerank(query: str, hits: list[Hit], top_n: int | None = None) -> list[Hit]:
    """Optional cross-encoder pass; falls back to a labelled lexical scorer."""
    top_n = top_n or settings.rerank_top_n
    candidates = hits[:top_n]
    scorer, label = _build_reranker()
    for hit in candidates:
        hit.rerank_score = float(scorer(query, hit.chunk.text))
    candidates.sort(key=lambda hit: hit.rerank_score or 0.0, reverse=True)
    return candidates + hits[top_n:]


_reranker = None
_reranker_label = ""


def _build_reranker():
    """Load the cross-encoder once, or fall back to a lexical scorer."""
    global _reranker, _reranker_label
    if _reranker is not None:
        return _reranker, _reranker_label

    try:
        from sentence_transformers import CrossEncoder

        model = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")

        def cross_score(query: str, text: str) -> float:
            return float(model.predict([(query, text)])[0])

        _reranker, _reranker_label = cross_score, "cross-encoder/ms-marco-MiniLM-L-6-v2"
        return _reranker, _reranker_label
    except Exception:
        pass

    def lexical_score(query: str, text: str) -> float:
        overlap = lexical_overlap(query, text)
        density = overlap * math.log1p(len(content_words(text)))
        return overlap + 0.01 * density

    _reranker, _reranker_label = lexical_score, "lexical-overlap-fallback"
    return _reranker, _reranker_label


def reranker_label() -> str:
    _build_reranker()
    return _reranker_label


def build_context(hits: list[Hit], max_chars: int = 6000) -> str:
    """Numbered evidence blocks the model is told to cite by number."""
    blocks: list[str] = []
    used = 0
    for number, hit in enumerate(hits, start=1):
        header = f"[{number}] file: {hit.chunk.filename} | page: {hit.chunk.page}"
        body = hit.chunk.text.strip()
        block = f"{header}\n{body}"
        if used + len(block) > max_chars and blocks:
            break
        blocks.append(block)
        used += len(block)
    return "\n\n".join(blocks)


def citations_from_hits(hits: list[Hit]) -> list[dict]:
    """One citation per (document, page), in retrieval order."""
    seen: set[tuple[str, int]] = set()
    output: list[dict] = []
    for number, hit in enumerate(hits, start=1):
        key = (hit.chunk.document_id, hit.chunk.page)
        if key in seen:
            continue
        seen.add(key)
        output.append({
            "source_number": number,
            "document_id": hit.chunk.document_id,
            "filename": hit.chunk.filename,
            "page": hit.chunk.page,
            "chunk_id": hit.chunk.chunk_id,
            "excerpt": truncate(hit.chunk.text, 400),
            "score": round(hit.score, 4),
        })
    return output


def retrieval_health() -> dict:
    return {
        "bm25": "rank-bm25" if HAS_BM25 else "term-frequency-fallback",
        "reranker": reranker_label() if settings.enable_reranker else "disabled",
    }
