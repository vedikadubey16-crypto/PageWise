"""Unit and integration tests for local SentenceTransformer EmbeddingManager."""

from __future__ import annotations

import math
import sys

import pytest

from backend.config import get_settings
from backend.services.embedding_manager import EmbeddingManager, get_embedding_manager
from backend.services.pdf_processor import ProcessedChunk
from backend.services.retriever import VectorRetriever
from backend.services.vector_store import VectorStore


def test_embedding_manager_lazy_loads_all_minilm_without_api_keys(monkeypatch):
    monkeypatch.delenv("EMBEDDING_API_KEY", raising=False)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HUGGINGFACE_API_KEY", raising=False)
    monkeypatch.setenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    get_settings.cache_clear()

    manager = EmbeddingManager()
    assert manager.model_name == "all-MiniLM-L6-v2"
    assert manager._model is None

    doc_vectors = manager.embed_documents(
        [
            "Retrieval-Augmented Generation retrieves relevant PDF passages.",
            "ChromaDB stores 384-dimensional cosine embeddings.",
        ]
    )
    assert manager._model is not None
    assert "sentence_transformers" in sys.modules
    assert len(doc_vectors) == 2
    for vec in doc_vectors:
        assert len(vec) == 384
        assert all(isinstance(v, float) for v in vec)
        assert math.sqrt(sum(v * v for v in vec)) == pytest.approx(1.0, rel=1e-5)

    query_vec = manager.embed_query("How does RAG retrieve PDF content?")
    assert len(query_vec) == 384
    assert math.sqrt(sum(v * v for v in query_vec)) == pytest.approx(1.0, rel=1e-5)


def test_embedding_manager_handles_empty_inputs():
    manager = EmbeddingManager(model_name="all-MiniLM-L6-v2")
    assert manager.embed_documents([]) == []
    with pytest.raises(ValueError, match="empty"):
        manager.embed_query("   ")


def test_get_embedding_manager_singleton_and_chromadb_compatibility(isolated_env):
    m1 = get_embedding_manager()
    m2 = get_embedding_manager()
    assert m1 is m2
    assert m1.model_name == "all-MiniLM-L6-v2"

    chunks = [
        ProcessedChunk(
            chunk_id="chunk-1",
            document_id="doc-1",
            document_name="sample.pdf",
            session_id="sess-1",
            page_number=1,
            chunk_index=0,
            text="Photosynthesis converts light energy into chemical energy in plants.",
        ),
        ProcessedChunk(
            chunk_id="chunk-2",
            document_id="doc-1",
            document_name="sample.pdf",
            session_id="sess-1",
            page_number=2,
            chunk_index=1,
            text="TCP/IP provides reliable ordered packet transmission over networks.",
        ),
    ]
    store = VectorStore()
    embeddings = m1.embed_documents([c.text for c in chunks])
    assert store.upsert_chunks(chunks, embeddings) == 2

    retriever = VectorRetriever(vector_store=store, embedding_manager=m1)
    hits = retriever.retrieve(
        session_id="sess-1",
        document_id="doc-1",
        query="How do plants convert sunlight into chemical energy?",
        top_k=1,
    )
    assert len(hits) == 1
    assert hits[0].chunk_id == "chunk-1"
    assert hits[0].score > 0.3
