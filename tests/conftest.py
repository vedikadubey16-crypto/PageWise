"""Shared pytest fixtures for PageWise tests."""

import os
from pathlib import Path

import pymupdf
import pytest

from backend.config import get_settings
from backend.database.supabase_client import reset_supabase_client
from backend.services.llm_client import reset_groq_cooldown


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate data_dir, chroma_dir, and clear cached settings for each test."""
    data_dir = tmp_path / "data"
    chroma_dir = tmp_path / "chroma_db"
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(chroma_dir))
    monkeypatch.setenv("CHROMA_COLLECTION_NAME", f"test_col_{os.getpid()}")
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test_groq_key_placeholder")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")
    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_KEY", "")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    get_settings.cache_clear()
    reset_supabase_client()
    reset_groq_cooldown()
    yield {"data_dir": data_dir, "chroma_dir": chroma_dir}
    get_settings.cache_clear()
    reset_supabase_client()
    reset_groq_cooldown()


@pytest.fixture()
def sample_pdf_bytes() -> bytes:
    """Create a realistic multi-page PDF in memory using PyMuPDF."""
    doc = pymupdf.open()

    page1 = doc.new_page()
    page1.insert_text(
        (72, 72),
        (
            "Chapter 1: Foundations of Retrieval-Augmented Generation\n\n"
            "Retrieval-Augmented Generation (RAG) combines dense vector retrieval with\n"
            "generative large language models to produce grounded answers.\n"
            "Unlike parametric memory alone, RAG retrieves relevant passages from an\n"
            "external knowledge base at query time, reducing hallucinations.\n\n"
            "Key Definition: Grounded Generation means every claim in the output\n"
            "is supported by retrieved source passages with explicit page citations."
        ),
        fontsize=11,
    )

    page2 = doc.new_page()
    page2.insert_text(
        (72, 72),
        (
            "Chapter 2: Chunking, Embeddings, and Vector Indexing\n\n"
            "Before indexing, documents are cleaned and split using\n"
            "RecursiveCharacterTextSplitter with controlled overlap such as 200 characters.\n"
            "Sentence Transformers such as all-MiniLM-L6-v2 encode each chunk into a\n"
            "384-dimensional dense embedding vector.\n\n"
            "ChromaDB stores these embeddings alongside metadata including document_name,\n"
            "page_number, and chunk_id so similarity search returns traceable sources."
        ),
        fontsize=11,
    )

    page3 = doc.new_page()
    page3.insert_text(
        (72, 72),
        (
            "Chapter 3: Map-Reduce Summarization and Evaluation\n\n"
            "For long documents that exceed a single context window, batch map-reduce\n"
            "summarization processes chunks in batches, produces intermediate summaries,\n"
            "and merges them into a final coherent summary.\n"
            "Main Takeaway: Always enforce session isolation so one user's PDF\n"
            "never appears in another user's retrieval results."
        ),
        fontsize=11,
    )

    doc.set_metadata({"title": "RAG Systems Guide", "author": "PageWise Test Suite"})
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes
