"""Local embedding generation using Sentence Transformers (lazy-loaded)."""

import logging
import os
from pathlib import Path
import tempfile
import threading
from typing import TYPE_CHECKING, Optional

from backend.config import get_settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

logger = logging.getLogger("pagewise.embedding_manager")

_MANAGER_LOCK = threading.Lock()
_CACHED_MANAGER: Optional["EmbeddingManager"] = None
_CACHED_MODEL_NAME: Optional[str] = None


def _ensure_writable_hf_cache() -> None:
    """Use a writable Hugging Face cache path in read-only serverless environments."""
    if os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"):
        cache_dir = Path(tempfile.gettempdir()) / "pagewise" / "hf_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("HF_HOME", str(cache_dir))
        os.environ.setdefault("SENTENCE_TRANSFORMERS_HOME", str(cache_dir))


class EmbeddingManager:
    """Generates normalized dense embeddings via local SentenceTransformer."""

    def __init__(self, model_name: Optional[str] = None) -> None:
        settings = get_settings()
        self._model_name = (model_name or settings.embedding_model or "all-MiniLM-L6-v2").strip()
        self._model: Optional["SentenceTransformer"] = None
        self._lock = threading.Lock()

    @property
    def model_name(self) -> str:
        return self._model_name

    def _get_model(self) -> "SentenceTransformer":
        """Load the SentenceTransformer model lazily on first use."""
        if self._model is None:
            with self._lock:
                if self._model is None:
                    _ensure_writable_hf_cache()
                    from sentence_transformers import SentenceTransformer

                    logger.info("Loading local SentenceTransformer model: %s", self._model_name)
                    self._model = SentenceTransformer(self._model_name)
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Generate normalized 384-dim embeddings for document chunks."""
        if not texts:
            return []
        model = self._get_model()
        vectors = model.encode(
            texts,
            batch_size=32,
            show_progress_bar=False,
            normalize_embeddings=True,
        )
        return [[float(x) for x in row] for row in vectors.tolist()]

    def embed_query(self, query: str) -> list[float]:
        """Generate a normalized embedding vector for a search query."""
        cleaned = (query or "").strip()
        if not cleaned:
            raise ValueError("Query text cannot be empty.")
        model = self._get_model()
        vector = model.encode(
            cleaned,
            show_progress_bar=False,
            normalize_embeddings=True,
        )
        return [float(x) for x in vector.tolist()]


def get_embedding_manager() -> EmbeddingManager:
    """Return a shared EmbeddingManager singleton for the active embedding model."""
    global _CACHED_MANAGER, _CACHED_MODEL_NAME
    model_name = (get_settings().embedding_model or "all-MiniLM-L6-v2").strip()
    if _CACHED_MANAGER is None or _CACHED_MODEL_NAME != model_name:
        with _MANAGER_LOCK:
            if _CACHED_MANAGER is None or _CACHED_MODEL_NAME != model_name:
                _CACHED_MANAGER = EmbeddingManager(model_name=model_name)
                _CACHED_MODEL_NAME = model_name
    return _CACHED_MANAGER
