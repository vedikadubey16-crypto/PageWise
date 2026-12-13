"""Stage 3 tests: Retriever, reranker hook, grounded RAG Q&A, history, and error handling."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.config import get_settings
from backend.main import create_app
from backend.services.rag_pipeline import INSUFFICIENT_INFO_TEXT, RAGPipeline
from backend.services.retriever import VectorRetriever
from backend.services.vector_store import StoredChunk


class _FakeLLM:
    """Deterministic test double for ChatGroq recording received prompts."""

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.calls: list[list[str]] = []

    def invoke(self, messages):
        self.calls.append([str(m.content) for m in messages])
        text = self._responses.pop(0) if self._responses else INSUFFICIENT_INFO_TEXT
        return SimpleNamespace(content=text)


class _ReverseScoreReranker:
    """Simple test reranker reversing chunk order to verify extensibility hook."""

    def rerank(self, query: str, chunks: list[StoredChunk], top_k: int) -> list[StoredChunk]:
        return list(reversed(chunks))[:top_k]


def test_retriever_and_reranker_hook(isolated_env, sample_pdf_bytes: bytes):
    app = create_app()
    headers = {"X-Session-ID": "session_retriever"}
    with TestClient(app) as client:
        doc = client.post(
            "/api/documents/upload?process_async=false",
            headers=headers,
            files={"file": ("rag_guide.pdf", sample_pdf_bytes, "application/pdf")},
        ).json()

        retriever = VectorRetriever()
        chunks = retriever.retrieve(
            session_id="session_retriever",
            document_id=doc["document_id"],
            query="How does map-reduce summarization work?",
            top_k=2,
        )
        assert len(chunks) == 2
        assert any(c.page_number == 3 for c in chunks)

        reranked_retriever = VectorRetriever(reranker=_ReverseScoreReranker())
        reranked = reranked_retriever.retrieve(
            session_id="session_retriever",
            document_id=doc["document_id"],
            query="How does map-reduce summarization work?",
            top_k=2,
        )
        assert len(reranked) == 2
        assert reranked[0].chunk_id != chunks[0].chunk_id or len(chunks) == 1


def test_chat_endpoint_grounded_qa_followup_and_insufficient_info(
    isolated_env, sample_pdf_bytes: bytes, monkeypatch
):
    app = create_app()
    headers = {"X-Session-ID": "session_chat_01"}
    other_headers = {"X-Session-ID": "session_chat_02"}

    fake_llm = _FakeLLM(
        responses=[
            "RAG combines dense vector retrieval with LLMs to reduce hallucinations [Page 1].",
            # Follow-up triggers 1 rewrite call + 1 QA call
            "all-MiniLM-L6-v2 embeddings and ChromaDB storage",
            "Chunks are embedded with all-MiniLM-L6-v2 and stored in ChromaDB with page metadata [Page 2].",
            # Out-of-scope question
            INSUFFICIENT_INFO_TEXT,
        ]
    )

    monkeypatch.setattr(
        "backend.routes.chat.get_rag_pipeline",
        lambda: RAGPipeline(llm=fake_llm),
    )

    with TestClient(app) as client:
        doc = client.post(
            "/api/documents/upload?process_async=false",
            headers=headers,
            files={"file": ("rag_guide.pdf", sample_pdf_bytes, "application/pdf")},
        ).json()
        doc_id = doc["document_id"]

        # Turn 1: Initial question
        r1 = client.post(
            "/api/chat",
            headers=headers,
            json={"document_id": doc_id, "question": "What is RAG?", "top_k": 3},
        )
        assert r1.status_code == 200, r1.text
        d1 = r1.json()
        assert d1["sufficient_context"] is True
        assert "[Page 1]" in d1["answer"]
        assert len(d1["sources"]) == 3
        assert all(s["document_id"] == doc_id for s in d1["sources"])

        # Turn 2: Follow-up question uses history
        r2 = client.post(
            "/api/chat",
            headers=headers,
            json={"document_id": doc_id, "question": "How are chunks indexed?", "top_k": 2},
        )
        assert r2.status_code == 200
        d2 = r2.json()
        assert "ChromaDB" in d2["answer"]
        assert d2["sufficient_context"] is True

        # Turn 3: Unrelated question yields insufficient_context=False and empty sources
        r3 = client.post(
            "/api/chat",
            headers=headers,
            json={"document_id": doc_id, "question": "What is the recipe for tiramisu?"},
        )
        assert r3.status_code == 200
        d3 = r3.json()
        assert d3["sufficient_context"] is False
        assert d3["sources"] == []
        assert "does not contain sufficient information" in d3["answer"]

        # Session history persisted for owner, blocked for other session
        hist = client.get(f"/api/chat/{doc_id}/history", headers=headers)
        assert hist.status_code == 200
        assert len(hist.json()["messages"]) == 6  # 3 user + 3 assistant

        assert client.get(f"/api/chat/{doc_id}/history", headers=other_headers).status_code == 404
        assert (
            client.post(
                "/api/chat",
                headers=other_headers,
                json={"document_id": doc_id, "question": "What is RAG?"},
            ).status_code
            == 404
        )

        # Clear history
        cleared = client.delete(f"/api/chat/{doc_id}/history", headers=headers)
        assert cleared.status_code == 200
        assert cleared.json()["messages"] == []


def test_chat_returns_503_when_groq_key_missing(
    isolated_env, sample_pdf_bytes: bytes, monkeypatch
):
    monkeypatch.setenv("GROQ_API_KEY", "your_groq_api_key_here")
    get_settings.cache_clear()

    app = create_app()
    headers = {"X-Session-ID": "session_no_key"}
    with TestClient(app) as client:
        doc = client.post(
            "/api/documents/upload?process_async=false",
            headers=headers,
            files={"file": ("rag_guide.pdf", sample_pdf_bytes, "application/pdf")},
        ).json()
        resp = client.post(
            "/api/chat",
            headers=headers,
            json={"document_id": doc["document_id"], "question": "What is RAG?"},
        )
    assert resp.status_code == 503
    assert "GROQ_API_KEY" in resp.json()["detail"]
