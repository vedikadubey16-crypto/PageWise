"""External HTTP embedding manager powered by httpx (zero PyTorch / SentenceTransformers)."""

from __future__ import annotations

import logging
import math
import threading
import time
from typing import Any, Optional

import httpx

from backend.config import get_settings

logger = logging.getLogger("pagewise.embeddings")


class EmbeddingError(RuntimeError):
    """Base error raised when generating document or query embeddings fails."""


class EmbeddingConfigurationError(EmbeddingError):
    """Raised when embedding API credentials or provider settings are missing/invalid."""


class EmbeddingAPIError(EmbeddingError):
    """Raised when the external embedding API request fails."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _l2_normalize(vector: list[float]) -> list[float]:
    """L2-normalize an embedding vector in pure Python for ChromaDB cosine similarity."""
    norm = math.sqrt(sum(v * v for v in vector))
    if norm <= 0.0:
        return [0.0 for _ in vector]
    return [v / norm for v in vector]


def _mean_pool_2d(token_vectors: list[list[Any]]) -> list[float]:
    """Mean-pool token-level embeddings [tokens x dim] into a single sentence vector."""
    if not token_vectors:
        return []
    dim = len(token_vectors[0])
    sums = [0.0] * dim
    count = len(token_vectors)
    for tok in token_vectors:
        for i, val in enumerate(tok):
            sums[i] += float(val)
    return [s / count for s in sums]


def _parse_embedding_response(
    payload: Any, *, expected_count: int, is_openai_style: bool
) -> list[list[float]]:
    """Parse HuggingFace feature-extraction or OpenAI-compatible embedding responses."""
    vectors: list[list[float]] = []

    if is_openai_style or (isinstance(payload, dict) and isinstance(payload.get("data"), list)):
        data_items = sorted(payload.get("data") or [], key=lambda item: item.get("index", 0))
        for item in data_items:
            raw_vec = item.get("embedding")
            if not isinstance(raw_vec, list) or not raw_vec:
                raise EmbeddingAPIError("Embedding API returned an invalid embedding entry.")
            vectors.append(_l2_normalize([float(x) for x in raw_vec]))
    elif isinstance(payload, list):
        if expected_count == 1 and payload and isinstance(payload[0], (int, float)):
            vectors.append(_l2_normalize([float(x) for x in payload]))
        else:
            for item in payload:
                if not isinstance(item, list) or not item:
                    raise EmbeddingAPIError("Embedding API returned malformed vector output.")
                if isinstance(item[0], list):
                    pooled = _mean_pool_2d(item)
                    vectors.append(_l2_normalize(pooled))
                else:
                    vectors.append(_l2_normalize([float(x) for x in item]))
    elif isinstance(payload, dict) and payload.get("error"):
        raise EmbeddingAPIError(f"Embedding API returned an error: {payload['error']}")
    else:
        raise EmbeddingAPIError("Embedding API returned an unexpected response format.")

    if len(vectors) != expected_count:
        raise EmbeddingAPIError(
            f"Embedding API vector count mismatch: expected {expected_count}, got {len(vectors)}."
        )
    return vectors


class EmbeddingManager:
    """Lightweight HTTP embedding client preserving SentenceTransformer cosine semantics."""

    def __init__(
        self,
        model_name: Optional[str] = None,
        api_key: Optional[str] = None,
        api_url: Optional[str] = None,
        provider: Optional[str] = None,
        client: Optional[httpx.Client] = None,
    ) -> None:
        settings = get_settings()
        self._model_name = (model_name or settings.embedding_model).strip()
        self._api_key = api_key
        self._api_url = api_url
        self._provider = provider
        self._client = client
        self._lock = threading.Lock()

    @property
    def model_name(self) -> str:
        return self._model_name

    def _get_client(self, timeout_seconds: float) -> httpx.Client:
        if self._client is None:
            with self._lock:
                if self._client is None:
                    self._client = httpx.Client(timeout=timeout_seconds, follow_redirects=True)
        return self._client

    def _resolve_runtime_config(self) -> tuple[str, str, str, int, int, float]:
        settings = get_settings()
        provider = (self._provider or settings.active_embedding_provider).strip().lower()

        if self._api_key is not None:
            api_key = self._api_key.strip()
        elif settings.is_embedding_configured:
            api_key = settings.embedding_api_key.strip()
        else:
            api_key = ""

        if not api_key:
            raise EmbeddingConfigurationError(
                "EMBEDDING_API_KEY (or HF_TOKEN) is not configured. "
                "Set a valid embedding API token in your environment."
            )

        if self._api_url is not None and self._api_url.strip():
            url = self._api_url.strip()
        elif self._model_name != settings.embedding_model and not settings.embedding_api_url.strip():
            if provider in {"openai", "openai_compatible", "openai-compatible"}:
                url = "https://api.openai.com/v1/embeddings"
            else:
                model_id = self._model_name if "/" in self._model_name else f"sentence-transformers/{self._model_name}"
                url = f"https://router.huggingface.co/hf-inference/models/{model_id}/pipeline/feature-extraction"
        else:
            url = settings.resolved_embedding_api_url

        return (
            provider,
            url,
            api_key,
            int(settings.embedding_batch_size),
            int(settings.embedding_max_retries),
            float(settings.embedding_timeout_seconds),
        )

    def _sanitize(self, text: str, api_key: str) -> str:
        if api_key and len(api_key) > 6:
            return text.replace(api_key, "[REDACTED]")
        return text

    def _call_embedding_api(self, texts: list[str]) -> list[list[float]]:
        provider, url, api_key, _, max_retries, timeout_seconds = self._resolve_runtime_config()
        is_openai_style = (
            provider in {"openai", "openai_compatible", "openai-compatible"}
            or url.rstrip("/").endswith("/embeddings")
        )
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any]
        if is_openai_style:
            model_id = self._model_name
            if "/" not in model_id and "huggingface.co" in url:
                model_id = f"sentence-transformers/{model_id}"
            payload = {"model": model_id, "input": texts}
        else:
            payload = {"inputs": texts, "options": {"wait_for_model": True}}

        client = self._get_client(timeout_seconds)
        last_error: Optional[EmbeddingAPIError] = None
        total_attempts = 1 + max(0, max_retries)

        for attempt in range(total_attempts):
            try:
                response = client.post(url, headers=headers, json=payload)
            except httpx.TimeoutException as exc:
                last_error = EmbeddingAPIError(f"Embedding API request timed out: {exc}")
                if attempt + 1 >= total_attempts:
                    raise last_error from exc
                time.sleep(min(8.0, 1.0 * (2**attempt)))
                continue
            except httpx.HTTPError as exc:
                safe = self._sanitize(str(exc), api_key)
                last_error = EmbeddingAPIError(f"Embedding API transport error: {safe}")
                if attempt + 1 >= total_attempts:
                    raise last_error from exc
                time.sleep(min(8.0, 1.0 * (2**attempt)))
                continue

            if response.status_code == 200:
                try:
                    data = response.json()
                except ValueError as exc:
                    raise EmbeddingAPIError("Embedding API returned invalid JSON.", status_code=200) from exc
                return _parse_embedding_response(
                    data, expected_count=len(texts), is_openai_style=is_openai_style
                )

            safe_body = self._sanitize(response.text[:300], api_key)
            if response.status_code in {401, 403}:
                raise EmbeddingConfigurationError(
                    f"Embedding API authentication failed (HTTP {response.status_code}). Check EMBEDDING_API_KEY / HF_TOKEN."
                )

            last_error = EmbeddingAPIError(
                f"Embedding API request failed (HTTP {response.status_code}): {safe_body}",
                status_code=response.status_code,
            )
            is_transient = response.status_code in {429, 502, 503, 504}
            if not is_transient or attempt + 1 >= total_attempts:
                logger.error("Embedding API failure (%d/%d): %s", attempt + 1, total_attempts, last_error)
                raise last_error

            delay = min(15.0, 1.5 * (2**attempt))
            try:
                err_json = response.json()
                if isinstance(err_json, dict) and err_json.get("estimated_time"):
                    delay = max(1.0, min(20.0, float(err_json["estimated_time"])))
            except Exception:
                pass
            retry_after = response.headers.get("Retry-After")
            if retry_after:
                try:
                    delay = max(delay, min(20.0, float(retry_after)))
                except ValueError:
                    pass
            logger.warning(
                "Transient embedding API HTTP %d on attempt %d/%d; retrying in %.2fs",
                response.status_code,
                attempt + 1,
                total_attempts,
                delay,
            )
            time.sleep(delay)

        assert last_error is not None
        raise last_error

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Generate L2-normalized dense embeddings for document chunks via external API."""
        if not texts:
            return []
        _, _, _, batch_size, _, _ = self._resolve_runtime_config()
        results: list[list[float]] = []
        for idx in range(0, len(texts), batch_size):
            batch = texts[idx : idx + batch_size]
            results.extend(self._call_embedding_api(batch))
        return results

    def embed_query(self, query: str) -> list[float]:
        """Generate an L2-normalized dense embedding for a single query via external API."""
        cleaned = (query or "").strip() or " "
        return self._call_embedding_api([cleaned])[0]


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
