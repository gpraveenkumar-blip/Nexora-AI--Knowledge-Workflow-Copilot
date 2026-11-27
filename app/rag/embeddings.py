"""Embedding providers, decoupled from whichever LLM answers questions.

The generative provider and the embedding model are independent choices.  Three
implementations are available:

``sentence_transformers``  local transformer encoder (needs the package + a model
                          download). Best quality per rupee, no per-call cost.
``openai``                any OpenAI-compatible ``/embeddings`` endpoint.
``hashing``               deterministic bag-of-words projection. No model, no
                          network, no download — clearly labelled everywhere it
                          is used, and good enough to demonstrate retrieval.

Every provider exposes a *fingerprint* (provider + model + dimension).  The
fingerprint is stamped on each chunk and each index; if it changes, the index is
stale and documents must be re-indexed.  Mixing vectors from two models in one
index silently destroys retrieval quality, so the code refuses to do it.
"""
from __future__ import annotations

import hashlib
import threading
from abc import ABC, abstractmethod
from collections.abc import Iterable
from pathlib import Path

import numpy as np

from app.core.config import settings
from app.core.errors import ConfigurationError, ValidationError
from app.core.logging import get_logger
from app.core.text import content_words

logger = get_logger(__name__)

HASHING_DIM = 256


class EmbeddingProvider(ABC):
    """Minimal contract: embed documents, embed a query, report a dimension."""

    name: str = "base"
    model: str = ""

    @property
    @abstractmethod
    def dimension(self) -> int: ...

    @property
    def fingerprint(self) -> str:
        return f"{self.name}:{self.model}:{self.dimension}"

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray:
        """Queries use the same encoder as documents; anything else is a bug."""
        return self.embed_documents([text])[0]

    # ---------------------------------------------------------- validation
    def _validate(self, matrix: np.ndarray, expected_rows: int) -> np.ndarray:
        array = np.asarray(matrix, dtype="float32")
        if array.ndim != 2:
            raise ValidationError(f"{self.name} returned a non-2D embedding matrix")
        if array.shape[0] != expected_rows:
            raise ValidationError(
                f"{self.name} returned {array.shape[0]} vectors for {expected_rows} texts"
            )
        if array.shape[1] != self.dimension:
            raise ValidationError(
                f"{self.name} returned dimension {array.shape[1]}, expected {self.dimension}. "
                "Re-index the knowledge base after changing the embedding model."
            )
        if not np.all(np.isfinite(array)):
            raise ValidationError(f"{self.name} returned non-finite embedding values")
        return array

    @staticmethod
    def _normalise(matrix: np.ndarray) -> np.ndarray:
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return (matrix / norms).astype("float32")


# ------------------------------------------------------------------ hashing
class HashingEmbeddings(EmbeddingProvider):
    """Deterministic feature hashing: unigrams + bigrams projected to 256 dims.

    This is a real (if weak) retrieval signal, not a placeholder that returns
    random numbers.  It is always reported as ``hashing-fallback`` so nobody
    mistakes it for a transformer.
    """

    name = "hashing"

    def __init__(self, model: str = "hashing-bow-v1", dim: int = HASHING_DIM) -> None:
        self.model = model
        self._dim = dim

    @property
    def dimension(self) -> int:
        return self._dim

    def _vector(self, text: str) -> np.ndarray:
        vector = np.zeros(self._dim, dtype="float32")
        tokens = content_words(text)
        for token in tokens:
            digest = hashlib.md5(token.encode("utf-8")).hexdigest()
            vector[int(digest[:8], 16) % self._dim] += 1.0
        for first, second in zip(tokens, tokens[1:], strict=False):
            digest = hashlib.md5(f"{first}_{second}".encode()).hexdigest()
            vector[int(digest[:8], 16) % self._dim] += 0.5
        return vector

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self._dim), dtype="float32")
        matrix = np.vstack([self._vector(text) for text in texts])
        return self._normalise(matrix)


# ----------------------------------------------------- sentence transformers
class SentenceTransformerEmbeddings(EmbeddingProvider):
    """Local encoder. Loaded lazily so importing the app never downloads a model."""

    name = "sentence_transformers"

    def __init__(self, model: str, batch_size: int = 32) -> None:
        self.model = model
        self.batch_size = batch_size
        self._encoder = None
        self._dim: int | None = None

    def _load(self):
        if self._encoder is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:  # pragma: no cover - depends on install
                raise ConfigurationError(
                    "EMBEDDING_PROVIDER=sentence_transformers but the package is not installed. "
                    "Run: pip install sentence-transformers (plus torch), or set "
                    "EMBEDDING_PROVIDER=hashing for a dependency-free demonstration.",
                    details={"provider": "sentence_transformers"},
                ) from exc
            logger.info("Loading embedding model %s", self.model)
            self._encoder = SentenceTransformer(self.model)
            self._dim = int(self._encoder.get_sentence_embedding_dimension())
        return self._encoder

    @property
    def dimension(self) -> int:
        if self._dim is None:
            if settings.embedding_dim:
                return settings.embedding_dim
            self._load()
        return int(self._dim or 0)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dimension), dtype="float32")
        encoder = self._load()
        matrix = encoder.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return self._validate(np.asarray(matrix, dtype="float32"), len(texts))


# ------------------------------------------------------ cloud embeddings
class OpenAICompatibleEmbeddings(EmbeddingProvider):
    """Any endpoint exposing ``POST {base}/embeddings`` with OpenAI's shape."""

    name = "openai"

    def __init__(self, model: str, api_key: str, base_url: str = "", dim: int = 0,
                 timeout: int = 60, client=None) -> None:
        if not api_key:
            raise ConfigurationError(
                "EMBEDDING_PROVIDER=openai needs an API key. Set EMBEDDING_API_KEY.",
                details={"provider": "openai-embeddings"},
            )
        self.model = model
        self.api_key = api_key
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.timeout = timeout
        self._dim = dim or settings.embedding_dim
        self._client = client
        self._owns_client = client is None

    @property
    def dimension(self) -> int:
        if not self._dim:
            probe = self.embed_documents(["dimension probe"])
            self._dim = int(probe.shape[1])
        return self._dim

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        import httpx

        if not texts:
            return np.zeros((0, self._dim or 1), dtype="float32")

        client = self._client or httpx.Client(timeout=self.timeout)
        try:
            response = client.post(
                f"{self.base_url}/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}",
                         "Content-Type": "application/json"},
                json={"model": self.model, "input": texts},
            )
        finally:
            if self._owns_client and self._client is None:
                client.close()

        if response.status_code >= 400:
            raise ConfigurationError(
                f"Embedding endpoint returned HTTP {response.status_code}: {response.text[:200]}",
                details={"provider": "openai-embeddings", "model": self.model},
            )
        payload = response.json()
        rows = payload.get("data") or []
        if len(rows) != len(texts):
            raise ValidationError("Embedding endpoint returned a different number of vectors")
        matrix = np.array([row["embedding"] for row in rows], dtype="float32")
        if not self._dim:
            self._dim = int(matrix.shape[1])
        return self._normalise(self._validate(matrix, len(texts)))


# ---------------------------------------------------------------- caching
class EmbeddingCache:
    """Content-addressed cache on disk: same text, same fingerprint, no recompute."""

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def _path(self, fingerprint: str, text: str) -> Path:
        digest = hashlib.sha256(f"{fingerprint}\x00{text}".encode()).hexdigest()
        return self.directory / fingerprint.replace(":", "_").replace("/", "_") / f"{digest}.npy"

    def get(self, fingerprint: str, text: str) -> np.ndarray | None:
        path = self._path(fingerprint, text)
        if not path.exists():
            self.misses += 1
            return None
        try:
            self.hits += 1
            return np.load(path)
        except Exception:  # a corrupt cache entry is a miss, never a crash
            self.misses += 1
            return None

    def put(self, fingerprint: str, text: str, vector: np.ndarray) -> None:
        path = self._path(fingerprint, text)
        with self._lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            np.save(path, vector.astype("float32"))

    def stats(self) -> dict:
        total = self.hits + self.misses
        return {"hits": self.hits, "misses": self.misses,
                "hit_rate": round(self.hits / total, 3) if total else 0.0}

    def clear(self) -> None:
        for path in self.directory.rglob("*.npy"):
            path.unlink(missing_ok=True)


# ---------------------------------------------------------------- factory
_cache: EmbeddingCache | None = None
_provider: EmbeddingProvider | None = None
_provider_lock = threading.Lock()


def get_cache() -> EmbeddingCache:
    global _cache
    if _cache is None:
        _cache = EmbeddingCache(settings.resolve(settings.embedding_cache_dir))
    return _cache


def _sentence_transformers_available() -> bool:
    try:
        import sentence_transformers  # noqa: F401

        return True
    except Exception:
        return False


def build_embedding_provider(force: str | None = None) -> EmbeddingProvider:
    choice = (force or settings.embedding_provider or "auto").strip().lower()
    if choice == "auto":
        if _sentence_transformers_available():
            choice = "sentence_transformers"
        elif settings.embedding_api_key:
            choice = "openai"
        else:
            choice = "hashing"

    if choice == "sentence_transformers":
        if not _sentence_transformers_available():
            if settings.embedding_provider == "auto":
                return HashingEmbeddings()
            raise ConfigurationError(
                "EMBEDDING_PROVIDER=sentence_transformers requires the sentence-transformers "
                "package and a local model. Install it, or set EMBEDDING_PROVIDER=hashing.",
                details={"provider": "sentence_transformers"},
            )
        return SentenceTransformerEmbeddings(settings.embedding_model, settings.embedding_batch_size)
    if choice == "openai":
        return OpenAICompatibleEmbeddings(
            model=settings.embedding_model if "/" not in settings.embedding_model else "text-embedding-3-small",
            api_key=settings.embedding_api_key,
            base_url=settings.embedding_base_url,
            dim=settings.embedding_dim,
        )
    if choice == "hashing":
        return HashingEmbeddings(dim=settings.embedding_dim or HASHING_DIM)
    raise ConfigurationError(
        f"Unknown EMBEDDING_PROVIDER '{choice}'. "
        "Use auto, sentence_transformers, openai or hashing."
    )


def get_embedding_provider() -> EmbeddingProvider:
    global _provider
    if _provider is None:
        with _provider_lock:
            if _provider is None:
                _provider = build_embedding_provider()
    return _provider


def set_embedding_provider(provider: EmbeddingProvider | None) -> None:
    """Test hook: inject a provider (or reset with ``None``)."""
    global _provider
    with _provider_lock:
        _provider = provider


def embed_with_cache(texts: Iterable[str], provider: EmbeddingProvider | None = None,
                     batch_size: int | None = None) -> np.ndarray:
    """Embed many texts, reusing the disk cache where possible."""
    provider = provider or get_embedding_provider()
    items = [text if text else " " for text in texts]
    if not items:
        return np.zeros((0, provider.dimension), dtype="float32")

    cache = get_cache()
    fingerprint = provider.fingerprint
    batch = batch_size or settings.embedding_batch_size

    output = np.zeros((len(items), provider.dimension), dtype="float32")
    pending: list[tuple[int, str]] = []
    for index, text in enumerate(items):
        cached = cache.get(fingerprint, text)
        if cached is not None and cached.shape[0] == provider.dimension:
            output[index] = cached
        else:
            pending.append((index, text))

    for start in range(0, len(pending), batch):
        window = pending[start:start + batch]
        vectors = provider.embed_documents([text for _, text in window])
        for offset, (index, text) in enumerate(window):
            output[index] = vectors[offset]
            cache.put(fingerprint, text, vectors[offset])
    return output


def embedding_status() -> dict:
    """Honest description of the embedding stack, for /health and Settings."""
    provider = get_embedding_provider()
    return {
        "provider": provider.name,
        "model": provider.model,
        "dimension": provider.dimension,
        "fingerprint": provider.fingerprint,
        "local_transformer": provider.name == "sentence_transformers",
        "cache": get_cache().stats(),
        "note": (
            "Deterministic hashing embedder: no model download, weaker semantic recall. "
            "Install sentence-transformers for transformer-quality retrieval."
            if provider.name == "hashing" else ""
        ),
    }
