"""Stage 2 tests: PDF text extraction, cleaning, and RecursiveCharacterTextSplitter."""

from pathlib import Path

import pymupdf
import pytest

from backend.services.pdf_processor import PDFProcessingError, extract_and_chunk_pdf
from backend.utils.text_utils import clean_extracted_text


def test_clean_extracted_text_normalizes_hyphens_and_spacing():
    raw = "Intro-\nduction\x00   to   RAG\r\n\r\n\r\n\r\nSecond   line\t\there."
    cleaned = clean_extracted_text(raw)
    assert cleaned == "Introduction to RAG\n\nSecond line here."


def test_extract_and_chunk_pdf_preserves_page_metadata(
    isolated_env, tmp_path: Path, sample_pdf_bytes: bytes
):
    pdf_path = tmp_path / "rag_guide.pdf"
    pdf_path.write_bytes(sample_pdf_bytes)

    result = extract_and_chunk_pdf(
        pdf_path=pdf_path,
        session_id="session_alpha",
        document_id="doc_123",
        document_name="rag_guide.pdf",
        chunk_size=220,
        chunk_overlap=40,
    )

    assert result.page_count == 3
    assert result.pdf_title == "RAG Systems Guide"
    assert result.pdf_author == "PageWise Test Suite"
    assert len(result.chunks) >= 3

    pages_seen = {chunk.page_number for chunk in result.chunks}
    assert pages_seen == {1, 2, 3}
    for idx, chunk in enumerate(result.chunks):
        assert chunk.chunk_index == idx
        assert chunk.document_id == "doc_123"
        assert chunk.session_id == "session_alpha"
        assert chunk.document_name == "rag_guide.pdf"
        assert chunk.chunk_id == f"doc_123_p{chunk.page_number}_c{idx}"


def test_extract_blank_pdf_raises_processing_error(isolated_env, tmp_path: Path):
    doc = pymupdf.open()
    doc.new_page()  # blank page with no text
    blank_path = tmp_path / "blank.pdf"
    doc.save(str(blank_path))
    doc.close()

    with pytest.raises(PDFProcessingError, match="No extractable text"):
        extract_and_chunk_pdf(
            pdf_path=blank_path,
            session_id="session_alpha",
            document_id="doc_blank",
            document_name="blank.pdf",
        )
