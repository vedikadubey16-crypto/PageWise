"""Sentence Transformers embedding manager."""

import threading
from typing import TYPE_CHECKING, Optional

from backend.config import get_settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer


class EmbeddingManager:
    """Lazy-loading wrapper around SentenceTransformer embeddings."""

    def __init__(self, model_name: Optional[str] = None) -> None:
        self._model_name = model_name or get_settings().embedding_model
        self._model: Optional["SentenceTransformer"] = None
        self._lock = threading.Lock()

    @property
    def model_name(self) -> str:
        return self._model_name

    def _get_model(self) -> "SentenceTransformer":
        if self._model is None:
            with self._lock:
                if self._model is None:
                    from sentence_transformers import SentenceTransformer

                    self._model = SentenceTransformer(self._model_name)
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Generate normalized dense embeddings for a list of document chunks."""
        if not texts:
            return []
        model = self._get_model()
        vectors = model.encode(
            texts,
            batch_size=32,
            show_progress_bar=False,
            normalize_embeddings=True,
        )
        return vectors.tolist()

    def embed_query(self, query: str) -> list[float]:
        """Generate a normalized dense embedding for a single user query."""
        model = self._get_model()
        vector = model.encode(
            query,
            show_progress_bar=False,
            normalize_embeddings=True,
        )
        return vector.tolist()


_manager_lock = threading.Lock()
_manager: Optional[EmbeddingManager] = None
_manager_model_name: Optional[str] = None


def get_embedding_manager() -> EmbeddingManager:
    """Return a cached EmbeddingManager matching current settings."""
    global _manager, _manager_model_name
    configured_model = get_settings().embedding_model
    with _manager_lock:
        if _manager is None or _manager_model_name != configured_model:
            _manager = EmbeddingManager(model_name=configured_model)
            _manager_model_name = configured_model
        return _manager
