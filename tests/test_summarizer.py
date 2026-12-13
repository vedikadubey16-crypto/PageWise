"""Stage 4 tests: RAG batch map-reduce summarization and key concepts extraction."""

import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.main import create_app
from backend.services.summarizer import SummarizerService


class _BatchTrackingFakeLLM:
    """Fake LLM that records every map and reduce call to verify batch processing."""

    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[list[str]] = []

    def invoke(self, messages):
        contents = [str(m.content) for m in messages]
        self.calls.append(contents)
        return SimpleNamespace(content=self._handler(len(self.calls), contents))


def test_batch_map_reduce_summarization_complete_and_section(
    isolated_env, sample_pdf_bytes: bytes, monkeypatch
):
    app = create_app()
    headers = {"X-Session-ID": "session_sum_01"}
    other_headers = {"X-Session-ID": "session_sum_02"}

    def _complete_handler(call_idx: int, contents: list[str]) -> str:
        joined = "\n".join(contents)
        if "Batch " in joined and "Excerpts:" in joined:
            return f"Intermediate summary for batch {call_idx} [Page {call_idx}]."
        return (
            "## Complete Summary\n"
            "RAG combines retrieval with generation [Page 1], uses ChromaDB [Page 2], "
            "and uses map-reduce summarization [Page 3]."
        )

    fake_llm = _BatchTrackingFakeLLM(_complete_handler)
    monkeypatch.setattr(
        "backend.routes.summary.get_summarizer_service",
        lambda: SummarizerService(llm=fake_llm),
    )

    with TestClient(app) as client:
        doc = client.post(
            "/api/documents/upload?process_async=false",
            headers=headers,
            files={"file": ("rag_guide.pdf", sample_pdf_bytes, "application/pdf")},
        ).json()
        doc_id = doc["document_id"]
        assert doc["chunk_count"] >= 3

        # With batch_size=1, each chunk is mapped in its own batch, proving no whole-PDF prompt dump.
        res = client.post(
            "/api/summary",
            headers=headers,
            json={"document_id": doc_id, "summary_type": "complete", "batch_size": 1},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["chunks_processed"] == doc["chunk_count"]
        assert data["batches_processed"] == doc["chunk_count"]
        assert data["pages_covered"] == [1, 2, 3]
        assert "Complete Summary" in data["content"]
        # Map calls + recursive/final reduce calls > batches_processed
        assert len(fake_llm.calls) > data["batches_processed"]

        # Verify cross-session access is rejected
        assert (
            client.post(
                "/api/summary",
                headers=other_headers,
                json={"document_id": doc_id, "summary_type": "short"},
            ).status_code
            == 404
        )


def test_section_summary_and_concepts_extraction(
    isolated_env, sample_pdf_bytes: bytes, monkeypatch
):
    app = create_app()
    headers = {"X-Session-ID": "session_concepts_01"}

    def _section_handler(_idx: int, contents: list[str]) -> str:
        joined = "\n".join(contents)
        if "Intermediate Summaries:" in joined:
            return json.dumps(
                {
                    "overview": "Structured chapter breakdown of the RAG guide.",
                    "sections": [
                        {
                            "title": "Chapter 1: Foundations of RAG",
                            "page_range": "Page 1",
                            "summary": "Explains RAG and Grounded Generation [Page 1].",
                        },
                        {
                            "title": "Chapter 2: Chunking and Indexing",
                            "page_range": "Page 2",
                            "summary": "Covers RecursiveCharacterTextSplitter and ChromaDB [Page 2].",
                        },
                    ],
                }
            )
        return "Intermediate section notes."

    section_llm = _BatchTrackingFakeLLM(_section_handler)
    monkeypatch.setattr(
        "backend.routes.summary.get_summarizer_service",
        lambda: SummarizerService(llm=section_llm),
    )

    with TestClient(app) as client:
        doc = client.post(
            "/api/documents/upload?process_async=false",
            headers=headers,
            files={"file": ("rag_guide.pdf", sample_pdf_bytes, "application/pdf")},
        ).json()
        doc_id = doc["document_id"]

        sec_resp = client.post(
            "/api/summary",
            headers=headers,
            json={"document_id": doc_id, "summary_type": "section", "batch_size": 2},
        )
        assert sec_resp.status_code == 200, sec_resp.text
        sec_data = sec_resp.json()
        assert len(sec_data["sections"]) == 2
        assert sec_data["sections"][0]["title"] == "Chapter 1: Foundations of RAG"
        assert "### Chapter 1: Foundations of RAG (Page 1)" in sec_data["content"]

        # Switch fake LLM to test /api/concepts structured JSON extraction
        def _concepts_handler(_idx: int, contents: list[str]) -> str:
            return json.dumps(
                {
                    "important_topics": [
                        "Retrieval-Augmented Generation",
                        "Vector Indexing with ChromaDB",
                    ],
                    "key_concepts": [
                        {
                            "term": "Grounded Generation",
                            "definition": "Every claim is backed by retrieved source passages.",
                            "pages": [1],
                        }
                    ],
                    "important_terminology": [
                        {
                            "term": "all-MiniLM-L6-v2",
                            "definition": "Sentence Transformer model producing 384-dim embeddings.",
                            "pages": [2],
                        }
                    ],
                    "main_takeaways": [
                        "Enforce strict session isolation in vector queries [Page 3]."
                    ],
                }
            )

        concepts_llm = _BatchTrackingFakeLLM(_concepts_handler)
        monkeypatch.setattr(
            "backend.routes.summary.get_summarizer_service",
            lambda: SummarizerService(llm=concepts_llm),
        )

        con_resp = client.post(
            "/api/concepts",
            headers=headers,
            json={"document_id": doc_id, "batch_size": 2},
        )
        assert con_resp.status_code == 200, con_resp.text
        con_data = con_resp.json()
        assert "Retrieval-Augmented Generation" in con_data["important_topics"]
        assert con_data["key_concepts"][0]["term"] == "Grounded Generation"
        assert con_data["important_terminology"][0]["term"] == "all-MiniLM-L6-v2"
        assert len(con_data["main_takeaways"]) == 1
        assert con_data["batches_processed"] >= 2
