"""Unit tests for lightweight httpx-based EmbeddingManager (zero PyTorch / SentenceTransformers)."""

from __future__ import annotations

import json
import math

import httpx
import pytest

from backend.config import get_settings
from backend.services.embedding_manager import (
    EmbeddingAPIError,
    EmbeddingConfigurationError,
    EmbeddingManager,
)


def test_embedding_manager_huggingface_batching_normalization_and_pooling(monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "huggingface")
    monkeypatch.setenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    monkeypatch.setenv("EMBEDDING_API_KEY", "hf_test_secret_token_123456")
    monkeypatch.setenv("EMBEDDING_API_URL", "")
    monkeypatch.setenv("EMBEDDING_BATCH_SIZE", "2")
    get_settings.cache_clear()

    seen_requests: list[tuple[str, str, dict]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_requests.append((str(request.url), request.headers.get("Authorization", ""), body))
        inputs = body["inputs"]
        if len(inputs) == 2:
            # Flat sentence embeddings
            return httpx.Response(200, json=[[3.0, 4.0], [0.0, 5.0]])
        # Token-level 3D matrix [1 x tokens x dim] -> tests mean pooling fallback
        return httpx.Response(200, json=[[[2.0, 0.0], [0.0, 2.0]]])

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    mgr = EmbeddingManager(client=client)

    docs = mgr.embed_documents(["chunk one", "chunk two", "chunk three"])
    assert len(docs) == 3
    assert len(seen_requests) == 2
    assert seen_requests[0][0] == (
        "https://router.huggingface.co/hf-inference/models/sentence-transformers/all-MiniLM-L6-v2/pipeline/feature-extraction"
    )
    assert seen_requests[0][1] == "Bearer hf_test_secret_token_123456"
    assert seen_requests[0][2]["options"] == {"wait_for_model": True}

    # Check L2 normalization for [3, 4] -> [0.6, 0.8] and pooled [[2,0],[0,2]] -> [1,1]/sqrt(2)
    assert docs[0] == pytest.approx([0.6, 0.8], rel=1e-6)
    assert docs[1] == pytest.approx([0.0, 1.0], rel=1e-6)
    assert math.sqrt(sum(v * v for v in docs[2])) == pytest.approx(1.0, rel=1e-6)

    q_vec = mgr.embed_query("query text")
    assert math.sqrt(sum(v * v for v in q_vec)) == pytest.approx(1.0, rel=1e-6)


def test_embedding_manager_openai_compatible_retries_and_secret_safety(monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "openai_compatible")
    monkeypatch.setenv("EMBEDDING_MODEL", "text-embedding-3-small")
    monkeypatch.setenv("EMBEDDING_API_KEY", "sk_live_secret_key_abcdef")
    monkeypatch.setenv("EMBEDDING_API_URL", "https://example.invalid/v1/embeddings")
    monkeypatch.setenv("EMBEDDING_MAX_RETRIES", "2")
    monkeypatch.setattr("backend.services.embedding_manager.time.sleep", lambda _s: None)
    get_settings.cache_clear()

    attempts = {"n": 0}

    def _handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return httpx.Response(503, json={"error": "Model loading", "estimated_time": 0.1})
        body = json.loads(request.content.decode("utf-8"))
        assert body["model"] == "text-embedding-3-small"
        assert body["input"] == ["a", "b"]
        # Reverse order indices verify index sorting
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": [0.0, 2.0]},
                    {"index": 0, "embedding": [4.0, 0.0]},
                ]
            },
        )

    mgr = EmbeddingManager(client=httpx.Client(transport=httpx.MockTransport(_handler)))
    vecs = mgr.embed_documents(["a", "b"])
    assert attempts["n"] == 2
    assert vecs[0] == pytest.approx([1.0, 0.0])
    assert vecs[1] == pytest.approx([0.0, 1.0])

    # Auth failure (401) raises EmbeddingConfigurationError immediately
    def _auth_fail(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="Unauthorized for sk_live_secret_key_abcdef")

    mgr_bad_auth = EmbeddingManager(client=httpx.Client(transport=httpx.MockTransport(_auth_fail)))
    with pytest.raises(EmbeddingConfigurationError, match="HTTP 401"):
        mgr_bad_auth.embed_query("hello")

    # Missing key raises clear EmbeddingConfigurationError
    monkeypatch.setenv("EMBEDDING_API_KEY", "")
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HUGGINGFACE_API_KEY", raising=False)
    get_settings.cache_clear()
    mgr_missing = EmbeddingManager()
    with pytest.raises(EmbeddingConfigurationError, match="EMBEDDING_API_KEY"):
        mgr_missing.embed_query("hello")

    # Transport error redacts secret cleanly
    monkeypatch.setenv("EMBEDDING_API_KEY", "sk_live_secret_key_abcdef")
    monkeypatch.setenv("EMBEDDING_MAX_RETRIES", "0")
    get_settings.cache_clear()

    def _boom(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Failed with sk_live_secret_key_abcdef")

    mgr_err = EmbeddingManager(client=httpx.Client(transport=httpx.MockTransport(_boom)))
    with pytest.raises(EmbeddingAPIError) as exc_info:
        mgr_err.embed_query("hello")
    assert "sk_live_secret_key_abcdef" not in str(exc_info.value)
