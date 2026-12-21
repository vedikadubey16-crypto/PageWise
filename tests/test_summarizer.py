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


def test_large_pdf_balanced_reduce_timeout_504_and_duplicate_job_prevention(
    isolated_env, monkeypatch
):
    import threading
    import pymupdf
    from backend.config import get_settings

    # Build a larger 14-page PDF (~14 chunks) to verify char-bounded batching & tree reduce
    doc = pymupdf.open()
    for p_num in range(1, 15):
        page = doc.new_page()
        body = (
            f"Section {p_num}: Distributed Retrieval Topic {p_num}.\n"
            + (f"Detailed technical explanation for page {p_num} covering RAG indexing and citations. " * 14)
        )
        page.insert_text((50, 60), body, fontsize=10)
    large_pdf = doc.tobytes()
    doc.close()

    monkeypatch.setenv("SUMMARY_MAX_BATCH_CHARS", "1800")
    monkeypatch.setenv("LLM_MAX_RETRIES", "1")
    monkeypatch.setenv("LLM_RETRY_BASE_DELAY_SECONDS", "0")
    get_settings.cache_clear()

    def _large_handler(idx: int, contents: list[str]) -> str:
        joined = "\n".join(contents)
        if "Intermediate Part" in joined:
            return f"Condensed intermediate group {idx} [Pages 1-14]."
        if "Intermediate Summaries:" in joined:
            return "Final executive synthesis covering all 14 pages [Pages 1-14]."
        return f"Map bullet summary {idx} [Page {idx}]."

    app = create_app()
    headers = {"X-Session-ID": "session_large_pdf"}
    large_llm = _BatchTrackingFakeLLM(_large_handler)
    monkeypatch.setattr(
        "backend.routes.summary.get_summarizer_service",
        lambda: SummarizerService(llm=large_llm),
    )

    with TestClient(app) as client:
        up = client.post(
            "/api/documents/upload?process_async=false",
            headers=headers,
            files={"file": ("large_manual.pdf", large_pdf, "application/pdf")},
        ).json()
        doc_id = up["document_id"]
        assert up["page_count"] == 14

        large_res = client.post(
            "/api/summary",
            headers=headers,
            json={"document_id": doc_id, "summary_type": "complete", "batch_size": 3},
        )
        assert large_res.status_code == 200, large_res.text
        large_data = large_res.json()
        assert large_data["pages_covered"] == list(range(1, 15))
        assert large_data["batches_processed"] >= 5
        assert "Final executive synthesis" in large_data["content"]

        # Exhausted 504 DEADLINE_EXCEEDED returns HTTP 504 Gateway Timeout (not generic 502)
        class _DeadlineLLM:
            def invoke(self, _messages):
                raise RuntimeError("504 DEADLINE_EXCEEDED. Deadline expired before operation could complete.")

        monkeypatch.setattr(
            "backend.routes.summary.get_summarizer_service",
            lambda: SummarizerService(llm=_DeadlineLLM()),
        )
        timeout_resp = client.post(
            "/api/summary",
            headers=headers,
            json={"document_id": doc_id, "summary_type": "short"},
        )
        assert timeout_resp.status_code == 504
        assert "504 DEADLINE_EXCEEDED" in timeout_resp.json()["detail"]

        # Duplicate concurrent summary request for same document/type returns 409 Conflict
        started = threading.Event()
        release = threading.Event()

        class _SlowLLM:
            def invoke(self, _messages):
                started.set()
                release.wait(timeout=5)
                return SimpleNamespace(content="Completed summary.")

        monkeypatch.setattr(
            "backend.routes.summary.get_summarizer_service",
            lambda: SummarizerService(llm=_SlowLLM()),
        )

        first_result: dict[str, int] = {}

        def _run_first():
            r = client.post(
                "/api/summary",
                headers=headers,
                json={"document_id": doc_id, "summary_type": "detailed"},
            )
            first_result["status"] = r.status_code

        t = threading.Thread(target=_run_first)
        t.start()
        assert started.wait(timeout=3)

        dup_resp = client.post(
            "/api/summary",
            headers=headers,
            json={"document_id": doc_id, "summary_type": "detailed"},
        )
        assert dup_resp.status_code == 409
        release.set()
        t.join(timeout=5)
        assert first_result["status"] == 200


def test_summary_reuses_cached_summary_without_extra_llm_calls(
    isolated_env, sample_pdf_bytes: bytes, monkeypatch
):
    call_count = {"n": 0}

    class _CountingSummaryLLM:
        def invoke(self, _messages):
            call_count["n"] += 1
            return SimpleNamespace(content="Cached Groq summary content.")

    monkeypatch.setattr(
        "backend.routes.summary.get_summarizer_service",
        lambda: SummarizerService(llm=_CountingSummaryLLM()),
    )

    app = create_app()
    headers = {"X-Session-ID": "session_cached_summary"}
    with TestClient(app) as client:
        doc_id = client.post(
            "/api/documents/upload?process_async=false",
            headers=headers,
            files={"file": ("rag_guide.pdf", sample_pdf_bytes, "application/pdf")},
        ).json()["document_id"]

        first = client.post(
            "/api/summary",
            headers=headers,
            json={"document_id": doc_id, "summary_type": "short"},
        )
        assert first.status_code == 200
        calls_after_first = call_count["n"]
        assert calls_after_first >= 1

        second = client.post(
            "/api/summary",
            headers=headers,
            json={"document_id": doc_id, "summary_type": "short"},
        )
        assert second.status_code == 200
        assert second.json()["content"] == first.json()["content"]
        assert call_count["n"] == calls_after_first


def test_upload_indexing_summary_diagnostics_and_chromadb_recovery(
    isolated_env, sample_pdf_bytes: bytes, monkeypatch, caplog
):
    import logging
    from backend.services.session_store import get_session_store
    from backend.services.vector_store import get_vector_store

    caplog.set_level(logging.INFO, logger="pagewise")

    class _SimpleLLM:
        def invoke(self, _messages):
            return SimpleNamespace(content="Recovered grounded summary [Page 1].")

    monkeypatch.setattr(
        "backend.routes.summary.get_summarizer_service",
        lambda: SummarizerService(llm=_SimpleLLM()),
    )

    app = create_app()
    headers = {"X-Session-ID": "session_recovery_01"}
    with TestClient(app) as client:
        up = client.post(
            "/api/documents/upload?process_async=false",
            headers=headers,
            files={"file": ("rag_guide.pdf", sample_pdf_bytes, "application/pdf")},
        )
        assert up.status_code == 201
        doc_id = up.json()["document_id"]
        assert up.json()["status"] == "indexed"
        assert "extracted_chars=" in caplog.text
        assert "stored_chunks=" in caplog.text
        assert f"document_id={doc_id}" in caplog.text
        vs = get_vector_store()
        assert f"collection={vs.collection_name}" in caplog.text

        # Simulate ChromaDB vector wipe while PDF remains saved on disk -> auto-recovery succeeds
        deleted_count = vs.delete_document_chunks("session_recovery_01", doc_id)
        assert deleted_count >= 1
        assert vs.count_document_chunks("session_recovery_01", doc_id) == 0

        res_recovered = client.post(
            "/api/summary",
            headers=headers,
            json={"document_id": doc_id, "summary_type": "short"},
        )
        assert res_recovered.status_code == 200, res_recovered.text
        assert "Recovered missing ChromaDB chunks" in caplog.text
        assert vs.count_document_chunks("session_recovery_01", doc_id) == deleted_count

        # Simulate Render ephemeral wipe: BOTH ChromaDB chunks and saved PDF file deleted while metadata remains
        vs.delete_document_chunks("session_recovery_01", doc_id)
        get_session_store().delete_pdf_file("session_recovery_01", doc_id)

        res_lost = client.post(
            "/api/summary",
            headers=headers,
            json={"document_id": doc_id, "summary_type": "complete"},
        )
        assert res_lost.status_code == 400
        assert "re-upload or replace this PDF" in res_lost.json()["detail"]
