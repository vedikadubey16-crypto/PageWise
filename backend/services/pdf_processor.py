"""PDF text extraction, preprocessing, and RecursiveCharacterTextSplitter chunking."""

from dataclasses import dataclass
import logging
from pathlib import Path
from typing import Optional

from backend.config import get_settings
from backend.utils.text_utils import clean_extracted_text

logger = logging.getLogger("pagewise.pdf")


class PDFProcessingError(Exception):
    """Raised when a PDF cannot be parsed or contains no extractable text."""


@dataclass(frozen=True)
class ProcessedChunk:
    """Single text chunk with full document and page provenance."""

    chunk_id: str
    text: str
    session_id: str
    document_id: str
    document_name: str
    page_number: int
    chunk_index: int


@dataclass(frozen=True)
class ExtractedPDFResult:
    """Extraction and chunking output for a single PDF document."""

    page_count: int
    pdf_title: Optional[str]
    pdf_author: Optional[str]
    chunks: list[ProcessedChunk]
    extracted_char_count: int = 0


def extract_and_chunk_pdf(
    pdf_path: Path,
    session_id: str,
    document_id: str,
    document_name: str,
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
) -> ExtractedPDFResult:
    """Extract text page-by-page using PyMuPDF, clean it, and split into chunks."""
    settings = get_settings()
    effective_chunk_size = chunk_size or settings.chunk_size
    effective_overlap = chunk_overlap if chunk_overlap is not None else settings.chunk_overlap

    if effective_overlap >= effective_chunk_size:
        effective_overlap = max(0, effective_chunk_size // 5)

    import pymupdf
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    try:
        doc = pymupdf.open(str(pdf_path))
    except Exception as exc:
        raise PDFProcessingError(f"Unable to open PDF file: {exc}") from exc

    try:
        if doc.needs_pass:
            raise PDFProcessingError("Password-protected PDFs are not supported.")

        page_count = len(doc)
        if page_count == 0:
            raise PDFProcessingError("The uploaded PDF contains zero pages.")

        raw_meta = doc.metadata or {}
        pdf_title = (raw_meta.get("title") or "").strip() or None
        pdf_author = (raw_meta.get("author") or "").strip() or None

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=effective_chunk_size,
            chunk_overlap=effective_overlap,
            length_function=len,
            separators=["\n\n", "\n", ". ", " ", ""],
        )

        all_chunks: list[ProcessedChunk] = []
        global_chunk_index = 0
        total_extracted_chars = 0

        for page_idx in range(page_count):
            page_number = page_idx + 1
            raw_text = doc[page_idx].get_text("text")
            cleaned = clean_extracted_text(raw_text)
            if not cleaned:
                continue
            total_extracted_chars += len(cleaned)

            page_splits = splitter.split_text(cleaned)
            for chunk_text in page_splits:
                normalized_chunk = chunk_text.strip()
                if not normalized_chunk:
                    continue
                chunk_id = f"{document_id}_p{page_number}_c{global_chunk_index}"
                all_chunks.append(
                    ProcessedChunk(
                        chunk_id=chunk_id,
                        text=normalized_chunk,
                        session_id=session_id,
                        document_id=document_id,
                        document_name=document_name,
                        page_number=page_number,
                        chunk_index=global_chunk_index,
                    )
                )
                global_chunk_index += 1

        if not all_chunks:
            logger.warning(
                "PDF extraction produced zero chunks: document_id=%s pages=%d extracted_chars=%d",
                document_id,
                page_count,
                total_extracted_chars,
            )
            raise PDFProcessingError(
                "No extractable text was found in this PDF. Scanned image-only PDFs are not supported."
            )

        logger.info(
            "PDF extracted and chunked: document_id=%s pages=%d extracted_chars=%d chunk_count=%d",
            document_id,
            page_count,
            total_extracted_chars,
            len(all_chunks),
        )
        return ExtractedPDFResult(
            page_count=page_count,
            pdf_title=pdf_title,
            pdf_author=pdf_author,
            chunks=all_chunks,
            extracted_char_count=total_extracted_chars,
        )
    finally:
        doc.close()
