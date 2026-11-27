"""Vector search behind a small interface, so FAISS is a choice and not a lock-in.

``FaissVectorStore`` uses ``IndexFlatIP`` over normalised vectors, which makes
the inner product equal to cosine similarity.  When FAISS is not installed a
NumPy implementation with identical semantics is used, and the health endpoint
reports which one is live.

Persistence is two files: the index and a JSON sidecar carrying the embedding
fingerprint, the dimension and the chunk ids.  A mismatch on load means the
index is stale, and the caller rebuilds rather than serving wrong neighbours.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import numpy as np

from app.core.errors import ValidationError
from app.core.logging import get_logger

logger = get_logger(__name__)

try:  # optional dependency, detected once
    import faiss  # type: ignore

    HAS_FAISS = True
except Exception:  # pragma: no cover - depends on install
    faiss = None  # type: ignore
    HAS_FAISS = False


class VectorStore:
    """Flat cosine index with an optional FAISS backend."""

    def __init__(self, dim: int, prefer_faiss: bool = True) -> None:
        self.dim = int(dim)
        self.use_faiss = bool(prefer_faiss and HAS_FAISS)
        self._lock = threading.RLock()
        self._index = None
        self._matrix = np.zeros((0, self.dim), dtype="float32")
        self.chunk_ids: list[str] = []

    # ---------------------------------------------------------- properties
    @property
    def backend(self) -> str:
        return "faiss" if self.use_faiss else "numpy"

    def __len__(self) -> int:
        if self.use_faiss and self._index is not None:
            return int(self._index.ntotal)
        return int(self._matrix.shape[0])

    # ------------------------------------------------------------- writing
    def build(self, vectors: np.ndarray, chunk_ids: list[str]) -> None:
        matrix = self._prepare(vectors)
        if len(chunk_ids) != matrix.shape[0]:
            raise ValidationError(
                f"{len(chunk_ids)} chunk ids for {matrix.shape[0]} vectors"
            )
        with self._lock:
            self.dim = matrix.shape[1] if matrix.size else self.dim
            self.chunk_ids = list(chunk_ids)
            if self.use_faiss:
                self._index = faiss.IndexFlatIP(self.dim)
                if matrix.shape[0]:
                    self._index.add(matrix)
                self._matrix = np.zeros((0, self.dim), dtype="float32")
            else:
                self._matrix = matrix

    def _prepare(self, vectors: np.ndarray) -> np.ndarray:
        matrix = np.asarray(vectors, dtype="float32")
        if matrix.ndim != 2:
            raise ValidationError("Vectors must be a 2D array")
        if matrix.shape[0] == 0:
            return matrix.reshape(0, self.dim)
        if self.dim and matrix.shape[1] != self.dim:
            raise ValidationError(
                f"Embedding dimension mismatch: index expects {self.dim}, got {matrix.shape[1]}. "
                "Re-index the knowledge base after changing the embedding model."
            )
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return (matrix / norms).astype("float32")

    # ------------------------------------------------------------- reading
    def search(self, query: np.ndarray, k: int, allowed_positions: set[int] | None = None
               ) -> list[tuple[int, float]]:
        """Return ``[(position_in_chunk_ids, cosine_score)]`` best first."""
        with self._lock:
            total = len(self)
            if total == 0 or k <= 0:
                return []
            vector = np.asarray(query, dtype="float32").reshape(1, -1)
            if vector.shape[1] != self.dim:
                raise ValidationError(
                    f"Query dimension {vector.shape[1]} does not match index dimension {self.dim}"
                )
            norm = np.linalg.norm(vector)
            if norm:
                vector = vector / norm

            # Filtering is done after scoring: a flat index of this size is fast,
            # and this keeps one code path for FAISS and NumPy.
            fetch = total if allowed_positions else min(max(k * 4, k), total)
            if self.use_faiss and self._index is not None:
                scores, positions = self._index.search(vector, fetch)
                pairs = [(int(p), float(s)) for s, p in zip(scores[0], positions[0], strict=False) if p != -1]
            else:
                if self._matrix.shape[0] == 0:
                    return []
                scores = self._matrix @ vector.reshape(-1)
                order = np.argsort(scores)[::-1][:fetch]
                pairs = [(int(i), float(scores[i])) for i in order]

            if allowed_positions is not None:
                pairs = [pair for pair in pairs if pair[0] in allowed_positions]
            return pairs[:k]

    # -------------------------------------------------------- persistence
    def save(self, directory: str | Path, fingerprint: str) -> None:
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        with self._lock:
            if self.use_faiss and self._index is not None:
                faiss.write_index(self._index, str(path / "vectors.faiss"))
                np.save(path / "vectors.npy.tmp", np.zeros((0, self.dim), dtype="float32"))
                (path / "vectors.npy.tmp").unlink(missing_ok=True)
            else:
                np.save(path / "vectors.npy", self._matrix)
                (path / "vectors.faiss").unlink(missing_ok=True)
            meta = {
                "backend": self.backend,
                "dim": self.dim,
                "fingerprint": fingerprint,
                "count": len(self.chunk_ids),
                "chunk_ids": self.chunk_ids,
            }
            (path / "index_meta.json").write_text(json.dumps(meta), encoding="utf-8")

    def load(self, directory: str | Path, fingerprint: str) -> bool:
        """Load a persisted index. Returns False when it does not match."""
        path = Path(directory)
        meta_path = path / "index_meta.json"
        if not meta_path.exists():
            return False
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return False
        if meta.get("fingerprint") != fingerprint:
            logger.info("Index fingerprint changed; a rebuild is required")
            return False

        with self._lock:
            self.dim = int(meta.get("dim", self.dim))
            self.chunk_ids = list(meta.get("chunk_ids") or [])
            if self.use_faiss and (path / "vectors.faiss").exists():
                self._index = faiss.read_index(str(path / "vectors.faiss"))
                if int(self._index.d) != self.dim:
                    return False
            else:
                npz = path / "vectors.npy"
                if not npz.exists():
                    return False
                matrix = np.load(npz)
                if matrix.size and matrix.shape[1] != self.dim:
                    return False
                self._matrix = matrix.astype("float32")
                self.use_faiss = False
            return len(self) == len(self.chunk_ids)


def backend_name() -> str:
    return "faiss" if HAS_FAISS else "numpy"
