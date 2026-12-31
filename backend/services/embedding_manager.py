"""Local embedding generation using Sentence Transformers (lazy-loaded)."""

import gc
import logging
import os
from pathlib import Path
import tempfile
import threading
import time
from typing import TYPE_CHECKING, Optional

from backend.config import get_settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

logger = logging.getLogger("pagewise.embedding_manager")

_MANAGER_LOCK = threading.Lock()
_CACHED_MANAGER: Optional["EmbeddingManager"] = None
_CACHED_MODEL_NAME: Optional[str] = None
_DEFAULT_BATCH_SIZE = 8


def _configure_runtime_env() -> None:
    """Configure Hugging Face cache and low-overhead tokenizer/telemetry settings."""
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    settings = get_settings()
    if settings.is_vercel:
        cache_dir = Path(tempfile.gettempdir()) / "pagewise" / "hf_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("HF_HOME", str(cache_dir))
        os.environ.setdefault("SENTENCE_TRANSFORMERS_HOME", str(cache_dir))
    elif settings.is_render and not os.environ.get("HF_HOME") and Path(settings.data_dir).is_absolute():
        cache_dir = settings.resolved_data_dir.parent / "hf_cache"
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

    @property
    def embedding_dimension(self) -> Optional[int]:
        if self._model is not None:
            getter = getattr(self._model, "get_embedding_dimension", None) or getattr(
                self._model, "get_sentence_embedding_dimension", None
            )
            dim = getter() if callable(getter) else None
            return int(dim) if dim is not None else None
        if self._model_name == "all-MiniLM-L6-v2":
            return 384
        return None

    def _get_model(self) -> "SentenceTransformer":
        """Load the SentenceTransformer model lazily on first use."""
        if self._model is None:
            with self._lock:
                if self._model is None:
                    started = time.perf_counter()
                    _configure_runtime_env()
                    import torch
                    from sentence_transformers import SentenceTransformer

                    try:
                        cpu_count = os.cpu_count() or 1
                        torch.set_num_threads(min(2, cpu_count))
                    except Exception:
                        pass

                    logger.info("Loading local SentenceTransformer model: %s", self._model_name)
                    self._model = SentenceTransformer(self._model_name, device="cpu")
                    logger.info(
                        "Loaded SentenceTransformer model %s in %.2fs (dim=%s)",
                        self._model_name,
                        time.perf_counter() - started,
                        self.embedding_dimension,
                    )
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Generate normalized dense embeddings for document chunks."""
        if not texts:
            return []
        import torch

        model = self._get_model()
        started = time.perf_counter()
        with torch.inference_mode():
            vectors = model.encode(
                texts,
                batch_size=_DEFAULT_BATCH_SIZE,
                show_progress_bar=False,
                normalize_embeddings=True,
            )
        result = [[float(x) for x in row] for row in vectors.tolist()]
        del vectors
        gc.collect()

        if len(result) != len(texts) or not result[0]:
            raise RuntimeError(
                f"Embedding generation mismatch: expected {len(texts)} vectors, got {len(result)}."
            )
        expected_dim = self.embedding_dimension or len(result[0])
        if any(len(vec) != expected_dim for vec in result):
            raise RuntimeError(
                f"Embedding dimension mismatch for model {self._model_name}: expected {expected_dim}."
            )

        logger.info(
            "Generated document embeddings: model=%s count=%d dim=%d elapsed=%.2fs",
            self._model_name,
            len(result),
            len(result[0]),
            time.perf_counter() - started,
        )
        return result

    def embed_query(self, query: str) -> list[float]:
        """Generate a normalized embedding vector for a search query."""
        cleaned = (query or "").strip()
        if not cleaned:
            raise ValueError("Query text cannot be empty.")
        import torch

        model = self._get_model()
        with torch.inference_mode():
            vector = model.encode(
                cleaned,
                show_progress_bar=False,
                normalize_embeddings=True,
            )
        result = [float(x) for x in vector.tolist()]
        expected_dim = self.embedding_dimension
        if not result or (expected_dim is not None and len(result) != expected_dim):
            raise RuntimeError(
                f"Query embedding dimension mismatch: got {len(result)}, expected {expected_dim}."
            )
        return result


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
