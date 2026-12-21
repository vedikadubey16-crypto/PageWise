"""Stage 2 integration tests: embeddings, ChromaDB storage, upload routes, and session isolation."""

from fastapi.testclient import TestClient
import pymupdf

from backend.main import create_app
from backend.services.embedding_manager import get_embedding_manager
from backend.services.vector_store import get_vector_store


def _make_single_page_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def test_upload_list_status_replace_delete_and_session_isolation(
    isolated_env, sample_pdf_bytes: bytes
):
    app = create_app()
    session_a = {"X-Session-ID": "user_session_aaa"}
    session_b = {"X-Session-ID": "user_session_bbb"}

    with TestClient(app) as client:
        # 1. Upload in session A
        resp = client.post(
            "/api/documents/upload?process_async=false",
            headers=session_a,
            files={"file": ("rag_guide.pdf", sample_pdf_bytes, "application/pdf")},
        )
        assert resp.status_code == 201, resp.text
        doc_a = resp.json()
        assert doc_a["status"] == "indexed"
        assert doc_a["page_count"] == 3
        assert doc_a["chunk_count"] >= 3
        doc_id_a = doc_a["document_id"]

        # 2. Upload distinct PDF in session B
        pdf_b = _make_single_page_pdf(
            "Quarterly Financial Report: Revenue grew by 42 percent in Q4 due to enterprise licenses."
        )
        resp_b = client.post(
            "/api/documents/upload?process_async=false",
            headers=session_b,
            files={"file": ("finance_q4.pdf", pdf_b, "application/pdf")},
        )
        assert resp_b.status_code == 201
        doc_id_b = resp_b.json()["document_id"]

        # 3. Verify strict session isolation on listing & direct access
        list_a = client.get("/api/documents", headers=session_a).json()["documents"]
        list_b = client.get("/api/documents", headers=session_b).json()["documents"]
        assert [d["document_id"] for d in list_a] == [doc_id_a]
        assert [d["document_id"] for d in list_b] == [doc_id_b]

        assert client.get(f"/api/documents/{doc_id_a}/status", headers=session_b).status_code == 404
        assert client.delete(f"/api/documents/{doc_id_a}", headers=session_b).status_code == 404

        # 4. Verify real ChromaDB retrieval respects (session_id, document_id)
        embedder = get_embedding_manager()
        vector_store = get_vector_store()
        query_vec = embedder.embed_query("What does ChromaDB store alongside embeddings?")
        hits_a = vector_store.similarity_search("user_session_aaa", doc_id_a, query_vec, top_k=3)
        assert len(hits_a) >= 1
        assert any(hit.page_number == 2 for hit in hits_a)
        assert all(hit.document_id == doc_id_a for hit in hits_a)

        # Cross-session search returns empty
        cross_hits = vector_store.similarity_search("user_session_bbb", doc_id_a, query_vec, top_k=3)
        assert cross_hits == []

        # 5. Replace document in session A and verify vectors update
        replacement_pdf = _make_single_page_pdf(
            "Solar Photosynthesis Overview: Chlorophyll absorbs sunlight in plant chloroplasts."
        )
        rep_resp = client.put(
            f"/api/documents/{doc_id_a}/replace?process_async=false",
            headers=session_a,
            files={"file": ("botany.pdf", replacement_pdf, "application/pdf")},
        )
        assert rep_resp.status_code == 200
        rep_doc = rep_resp.json()
        assert rep_doc["filename"] == "botany.pdf"
        assert rep_doc["page_count"] == 1
        assert rep_doc["status"] == "indexed"

        chunks_after_replace = vector_store.get_document_chunks("user_session_aaa", doc_id_a)
        assert len(chunks_after_replace) >= 1
        assert all("Chlorophyll" in c.text for c in chunks_after_replace)

        # 6. Delete document in session A and verify ChromaDB + session store cleanup
        del_resp = client.delete(f"/api/documents/{doc_id_a}", headers=session_a)
        assert del_resp.status_code == 200
        assert del_resp.json()["deleted"] is True
        assert vector_store.get_document_chunks("user_session_aaa", doc_id_a) == []
        assert client.get("/api/documents", headers=session_a).json()["documents"] == []


def test_reject_invalid_non_pdf_upload(isolated_env):
    app = create_app()
    with TestClient(app) as client:
        resp = client.post(
            "/api/documents/upload?process_async=false",
            headers={"X-Session-ID": "user_session_test"},
            files={"file": ("notes.txt", b"just plain text", "text/plain")},
        )
    assert resp.status_code == 400
    assert "Only PDF files" in resp.json()["detail"]


def test_async_upload_and_multipage_indexing_pipeline(isolated_env):
    import time

    doc = pymupdf.open()
    for p in range(1, 19):
        page = doc.new_page()
        page.insert_text(
            (72, 72),
            (
                f"Page {p}: Neural retrieval architectures combine dense embeddings with vector databases. "
                f"All-MiniLM-L6-v2 produces 384-dimensional normalized vectors for cosine search in ChromaDB. "
            )
            * 8,
            fontsize=11,
        )
    pdf_bytes = doc.tobytes()
    doc.close()

    app = create_app()
    headers = {"X-Session-ID": "user_async_pipeline"}
    with TestClient(app) as client:
        created = client.post(
            "/api/documents/upload?process_async=true",
            headers=headers,
            files={"file": ("long_rag.pdf", pdf_bytes, "application/pdf")},
        )
        assert created.status_code == 201
        doc_id = created.json()["document_id"]

        deadline = time.monotonic() + 30.0
        final_doc = created.json()
        while final_doc["status"] not in {"indexed", "failed"} and time.monotonic() < deadline:
            time.sleep(0.1)
            status_resp = client.get(f"/api/documents/{doc_id}/status", headers=headers)
            assert status_resp.status_code == 200
            final_doc = status_resp.json()

        assert final_doc["status"] == "indexed", final_doc
        assert final_doc["page_count"] == 18
        assert final_doc["chunk_count"] >= 18

        vector_store = get_vector_store()
        stored = vector_store.get_document_chunks("user_async_pipeline", doc_id)
        assert len(stored) == final_doc["chunk_count"]
        assert vector_store.count_document_chunks("user_async_pipeline", doc_id) == len(stored)


def test_pipeline_marks_failed_when_chromadb_verification_is_incomplete(isolated_env, monkeypatch):
    pdf_bytes = _make_single_page_pdf(
        "Dense vector indexing verification test document with meaningful content."
    )
    app = create_app()
    headers = {"X-Session-ID": "user_verify_fail"}
    monkeypatch.setattr(
        "backend.services.vector_store.VectorStore.count_document_chunks",
        lambda self, _sid, _did: 0,
    )
    with TestClient(app) as client:
        resp = client.post(
            "/api/documents/upload?process_async=false",
            headers=headers,
            files={"file": ("broken_index.pdf", pdf_bytes, "application/pdf")},
        )
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "failed"
    assert "ChromaDB verification failed" in (data.get("error_detail") or "")


def test_retry_document_indexing_clears_partial_chunks_and_recovers(isolated_env, monkeypatch):
    pdf_bytes = _make_single_page_pdf(
        "Retry recovery test document explaining cosine similarity and embeddings."
    )
    app = create_app()
    headers = {"X-Session-ID": "user_retry_flow"}
    original_count = get_vector_store().count_document_chunks

    with TestClient(app) as client:
        monkeypatch.setattr(
            "backend.services.vector_store.VectorStore.count_document_chunks",
            lambda self, _sid, _did: 0,
        )
        failed = client.post(
            "/api/documents/upload?process_async=false",
            headers=headers,
            files={"file": ("retry.pdf", pdf_bytes, "application/pdf")},
        ).json()
        assert failed["status"] == "failed"
        doc_id = failed["document_id"]

        # Restore real verification and retry without re-uploading
        monkeypatch.setattr(
            "backend.services.vector_store.VectorStore.count_document_chunks",
            original_count.__func__,
        )
        retried = client.post(
            f"/api/documents/{doc_id}/retry?process_async=false",
            headers=headers,
        )
        assert retried.status_code == 200, retried.text
        retried_doc = retried.json()
        assert retried_doc["status"] == "indexed"
        assert get_vector_store().count_document_chunks("user_retry_flow", doc_id) == retried_doc["chunk_count"]

        # Missing PDF on ephemeral disk produces a clear 409 instead of crashing
        from backend.services.session_store import get_session_store

        get_session_store().delete_pdf_file("user_retry_flow", doc_id)
        missing_pdf_retry = client.post(
            f"/api/documents/{doc_id}/retry?process_async=false",
            headers=headers,
        )
        assert missing_pdf_retry.status_code == 409
        assert "no longer available on disk" in missing_pdf_retry.json()["detail"]
