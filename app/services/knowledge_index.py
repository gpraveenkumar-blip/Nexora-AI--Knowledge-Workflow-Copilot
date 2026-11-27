"""The live knowledge index: database ↔ embeddings ↔ FAISS ↔ BM25.

One process-wide index, rebuilt from the database whenever documents change.
The database is the source of truth; the vector index is a derived artefact and
is persisted only so a restart does not have to re-embed everything.

Access control happens *inside* retrieval: the caller passes the documents it is
allowed to see, and only those positions can be returned.  A user therefore
cannot reach another user's chunks even by guessing a query.
"""
from __future__ import annotations

import threading
from collections.abc import Iterable

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import get_logger
from app.db.models import Document, DocumentChunk
from app.rag.embeddings import embed_with_cache, embedding_status, get_embedding_provider
from app.rag.retrieval import BM25Index, ChunkRecord, Hit, hybrid_retrieve, select_evidence
from app.rag.vector_store import VectorStore, backend_name

logger = get_logger(__name__)


class KnowledgeIndex:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.chunks: list[ChunkRecord] = []
        self.vectors = np.zeros((0, 0), dtype="float32")
        self.store: VectorStore | None = None
        self.bm25: BM25Index | None = None
        self.fingerprint: str = ""
        self.version: int = 0          # bumped on every mutation
        self.loaded_version: int = -1
        self.last_build_ms: float = 0.0

    # ------------------------------------------------------------- building
    def invalidate(self) -> None:
        with self._lock:
            self.version += 1

    def _chunk_rows(self, db: Session) -> list[ChunkRecord]:
        rows = db.execute(
            select(
                DocumentChunk.id,
                DocumentChunk.document_id,
                DocumentChunk.owner_id,
                DocumentChunk.page_number,
                DocumentChunk.chunk_index,
                DocumentChunk.text,
                Document.filename,
            )
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(Document.status == "indexed")
            .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
        ).all()
        return [
            ChunkRecord(
                chunk_id=row[0],
                document_id=row[1],
                owner_id=row[2],
                page=row[3],
                chunk_index=row[4],
                text=row[5],
                filename=row[6],
            )
            for row in rows
        ]

    def rebuild(self, db: Session) -> None:
        """Full rebuild from the database. Safe to call at any time."""
        import time

        started = time.perf_counter()
        chunks = self._chunk_rows(db)
        provider = get_embedding_provider()
        fingerprint = provider.fingerprint

        vectors = (
            embed_with_cache([chunk.text for chunk in chunks], provider)
            if chunks
            else np.zeros((0, provider.dimension), dtype="float32")
        )

        store = VectorStore(dim=provider.dimension)
        store.build(vectors, [chunk.chunk_id for chunk in chunks])

        with self._lock:
            self.chunks = chunks
            self.vectors = vectors
            self.store = store
            self.bm25 = BM25Index([chunk.text for chunk in chunks])
            self.fingerprint = fingerprint
            self.loaded_version = self.version
            self.last_build_ms = (time.perf_counter() - started) * 1000

        try:
            store.save(settings.resolve(settings.index_dir), fingerprint)
        except Exception as exc:  # persistence is an optimisation, not a requirement
            logger.warning("Could not persist the vector index: %s", exc)

        logger.info(
            "Knowledge index rebuilt",
            extra={"extra_fields": {"chunks": len(chunks), "dim": provider.dimension,
                                    "backend": store.backend,
                                    "ms": round(self.last_build_ms, 1)}},
        )

    def ensure_loaded(self, db: Session) -> None:
        if self.loaded_version == self.version and self.store is not None:
            return
        self.rebuild(db)

    # ------------------------------------------------------------ searching
    def allowed_positions(self, owner_id: str, document_ids: Iterable[str] | None = None,
                          is_admin: bool = False) -> set[int]:
        wanted = {str(doc) for doc in document_ids} if document_ids else None
        allowed: set[int] = set()
        for position, chunk in enumerate(self.chunks):
            if wanted is not None:
                if chunk.document_id in wanted:
                    allowed.add(position)
            elif is_admin or chunk.owner_id == owner_id:
                allowed.add(position)
        return allowed

    def search(
        self,
        db: Session,
        query: str,
        *,
        owner_id: str,
        document_ids: Iterable[str] | None = None,
        top_k: int | None = None,
        is_admin: bool = False,
    ) -> list[Hit]:
        self.ensure_loaded(db)
        with self._lock:
            if self.store is None or not self.chunks:
                return []
            allowed = self.allowed_positions(owner_id, document_ids, is_admin)
            if not allowed:
                return []
            provider = get_embedding_provider()
            return hybrid_retrieve(
                query,
                self.chunks,
                embed_query=provider.embed_query,
                vector_store=self.store,
                bm25=self.bm25,
                top_k=top_k or settings.retrieval_top_k,
                allowed=allowed,
            )

    def evidence(
        self,
        db: Session,
        query: str,
        *,
        owner_id: str,
        document_ids: Iterable[str] | None = None,
        is_admin: bool = False,
        final_k: int | None = None,
    ) -> list[Hit]:
        hits = self.search(db, query, owner_id=owner_id, document_ids=document_ids,
                           is_admin=is_admin)
        if settings.enable_reranker and hits:
            from app.rag.retrieval import rerank

            hits = rerank(query, hits)
        provider_name = get_embedding_provider().name
        kept = select_evidence(
            query,
            hits,
            require_lexical_overlap=(provider_name == "hashing"),
        )
        return kept[: (final_k or settings.final_top_k)]

    # -------------------------------------------------------------- status
    def status(self) -> dict:
        with self._lock:
            return {
                "loaded": self.store is not None,
                "chunks": len(self.chunks),
                "dimension": int(self.vectors.shape[1]) if self.vectors.size else 0,
                "vector_backend": self.store.backend if self.store else backend_name(),
                "bm25": "rank-bm25" if self.bm25 is not None else "not built",
                "embedding": embedding_status(),
                "fingerprint": self.fingerprint,
                "last_build_ms": round(self.last_build_ms, 1),
                "stale": self.loaded_version != self.version,
            }


_index: KnowledgeIndex | None = None
_index_lock = threading.Lock()


def get_index() -> KnowledgeIndex:
    global _index
    if _index is None:
        with _index_lock:
            if _index is None:
                _index = KnowledgeIndex()
    return _index


def reset_index() -> None:
    """Test hook."""
    global _index
    with _index_lock:
        _index = None
