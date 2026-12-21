"""RAG-based batch map-reduce summarization and concept extraction service."""

from contextlib import contextmanager
import logging
import threading
from typing import Any, Optional

from backend.config import get_settings
from backend.models.schemas import (
    ConceptDefinition,
    ConceptsResponse,
    DocumentMetadata,
    SectionSummaryItem,
    SummaryResponse,
    SummaryType,
)
from backend.services.llm_client import get_chat_llm, invoke_llm
from backend.services.vector_store import StoredChunk, VectorStore, get_vector_store
from backend.utils.text_utils import parse_json_object

logger = logging.getLogger("pagewise.summarizer")

_ACTIVE_JOBS_LOCK = threading.Lock()
_ACTIVE_SUMMARY_JOBS: set[tuple[str, str, str]] = set()


class SummaryInProgressError(RuntimeError):
    """Raised when an identical summary or concept extraction job is already running."""


@contextmanager
def _claim_job(session_id: str, document_id: str, job_type: str):
    key = (session_id, document_id, job_type)
    with _ACTIVE_JOBS_LOCK:
        if key in _ACTIVE_SUMMARY_JOBS:
            raise SummaryInProgressError(
                "Summary generation is already in progress for this document. Please wait for it to finish."
            )
        _ACTIVE_SUMMARY_JOBS.add(key)
    try:
        yield
    finally:
        with _ACTIVE_JOBS_LOCK:
            _ACTIVE_SUMMARY_JOBS.discard(key)


_MAP_SUMMARY_SYSTEM = """You are PageWise, an accurate academic and technical summarizer.
Summarize ONLY the provided batch of document chunks from a PDF.
Keep the intermediate summary concise (under 220 words) using dense bullet points.
Preserve key facts, arguments, named concepts, definitions, and page numbers [Page X].
Do NOT invent information outside these excerpts."""

_REDUCE_SUMMARY_PROMPTS: dict[SummaryType, str] = {
    SummaryType.COMPLETE: (
        "Synthesize the intermediate batch summaries into a complete, well-structured document summary. "
        "Include an executive overview, core themes/sections in logical order, and preserved [Page X] citations."
    ),
    SummaryType.SHORT: (
        "Synthesize the intermediate batch summaries into a concise short summary: "
        "1 brief overview paragraph followed by 3–5 crisp bullet points with [Page X] references."
    ),
    SummaryType.DETAILED: (
        "Synthesize the intermediate batch summaries into a detailed, comprehensive summary. "
        "Preserve supporting explanations, technical details, examples, and [Page X] citations using clear headings."
    ),
    SummaryType.IMPORTANT_POINTS: (
        "Extract and organize the most important points from the intermediate batch summaries "
        "as clear, prioritized bullet points grouped by theme, each citing [Page X]."
    ),
    SummaryType.SECTION: (
        "Organize the intermediate batch summaries into sequential chapter-wise or section-wise summaries. "
        "Return ONLY valid JSON with this exact schema:\n"
        '{"overview": "short overall intro", "sections": [{"title": "Section Title", "page_range": "Pages 1-2", "summary": "Grounded summary with [Page X]"}]}\n'
        "Base every section strictly on the provided intermediate summaries."
    ),
}

_MAP_CONCEPTS_SYSTEM = """You are PageWise, an educational knowledge extractor.
From ONLY the provided PDF chunks, extract important topics, key concepts with definitions, important terminology, and main takeaways.
Return ONLY valid JSON matching:
{
  "important_topics": ["topic 1"],
  "key_concepts": [{"term": "Concept Name", "definition": "Grounded definition", "pages": [1]}],
  "important_terminology": [{"term": "Term", "definition": "Meaning in document", "pages": [1]}],
  "main_takeaways": ["Takeaway with key insight"]
}
Do not invent terms or definitions not present in the chunks."""

_REDUCE_CONCEPTS_SYSTEM = """You are PageWise. Merge and deduplicate the batch-extracted JSON knowledge objects into one clean, grounded JSON response.
Preserve page numbers accurately and keep definitions faithful to the document.
Return ONLY valid JSON matching:
{
  "important_topics": ["..."],
  "key_concepts": [{"term": "...", "definition": "...", "pages": [1, 2]}],
  "important_terminology": [{"term": "...", "definition": "...", "pages": [1]}],
  "main_takeaways": ["..."]
}"""


def _build_controlled_batches(
    chunks: list[StoredChunk],
    max_chunks_per_batch: int,
    max_chars_per_batch: Optional[int] = None,
) -> list[list[StoredChunk]]:
    """Group chunks into controlled batches respecting both chunk count and character budget."""
    char_limit = max_chars_per_batch or get_settings().summary_max_batch_chars
    batches: list[list[StoredChunk]] = []
    current_batch: list[StoredChunk] = []
    current_chars = 0

    for chunk in chunks:
        chunk_len = len(chunk.text)
        exceeds_count = len(current_batch) >= max_chunks_per_batch
        exceeds_chars = current_batch and (current_chars + chunk_len > char_limit)
        if exceeds_count or exceeds_chars:
            batches.append(current_batch)
            current_batch = []
            current_chars = 0
        current_batch.append(chunk)
        current_chars += chunk_len

    if current_batch:
        batches.append(current_batch)
    return batches


def _group_texts_by_budget(
    items: list[str],
    max_items: int,
    max_chars: int = 6500,
) -> list[list[str]]:
    """Partition intermediate summaries into reduce groups within count and character limits."""
    groups: list[list[str]] = []
    current: list[str] = []
    current_chars = 0
    for text in items:
        text_len = len(text)
        if current and (len(current) >= max_items or current_chars + text_len > max_chars):
            groups.append(current)
            current = []
            current_chars = 0
        current.append(text)
        current_chars += text_len
    if current:
        groups.append(current)
    return groups


def _format_chunk_batch(batch: list[StoredChunk]) -> str:
    return "\n\n---\n\n".join(
        f"[Page {c.page_number} | Chunk {c.chunk_index}]\n{c.text}" for c in batch
    )


def _coerce_definitions(raw_items: Any) -> list[ConceptDefinition]:
    if not isinstance(raw_items, list):
        return []
    results: list[ConceptDefinition] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        term = str(item.get("term") or "").strip()
        definition = str(item.get("definition") or "").strip()
        if not term or not definition:
            continue
        raw_pages = item.get("pages") or []
        pages: list[int] = []
        if isinstance(raw_pages, list):
            for p in raw_pages:
                try:
                    pages.append(int(p))
                except (TypeError, ValueError):
                    continue
        results.append(
            ConceptDefinition(
                term=term,
                definition=definition,
                pages=sorted(set(pages)),
            )
        )
    return results


def _coerce_str_list(raw_items: Any) -> list[str]:
    if not isinstance(raw_items, list):
        return []
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw_items:
        text = str(item).strip()
        if text and text.lower() not in seen:
            seen.add(text.lower())
            cleaned.append(text)
    return cleaned


class SummarizerService:
    """Implements map-reduce batch RAG summarization and concept extraction."""

    def __init__(
        self,
        vector_store: Optional[VectorStore] = None,
        llm: Optional[Any] = None,
    ) -> None:
        self._vector_store = vector_store
        self._llm = llm

    def _get_vector_store(self) -> VectorStore:
        return self._vector_store or get_vector_store()

    def _get_llm(self) -> Any:
        return self._llm or get_chat_llm()

    def _load_or_recover_chunks(
        self, document: DocumentMetadata, vector_store: VectorStore
    ) -> list[StoredChunk]:
        """Fetch indexed chunks from ChromaDB; recover from saved PDF if disk vectors were reset."""
        chunks = vector_store.get_document_chunks(document.session_id, document.document_id)
        collection_name = getattr(vector_store, "collection_name", get_settings().chroma_collection_name)
        logger.info(
            "Summary retrieval check: document_id=%s session_id=%s collection=%s retrieved_chunks=%d expected_chunks=%d",
            document.document_id,
            document.session_id,
            collection_name,
            len(chunks),
            document.chunk_count,
        )
        if chunks:
            return chunks

        # Only attempt recovery against the real default store (not injected unit-test VectorStore doubles)
        if self._vector_store is None:
            from backend.services.embedding_manager import get_embedding_manager
            from backend.services.pdf_processor import extract_and_chunk_pdf
            from backend.services.session_store import get_session_store

            pdf_path = get_session_store().pdf_path(document.session_id, document.document_id)
            if pdf_path.exists():
                logger.warning(
                    "ChromaDB had 0 chunks for indexed document_id=%s; re-indexing from saved PDF %s",
                    document.document_id,
                    pdf_path.name,
                )
                extraction = extract_and_chunk_pdf(
                    pdf_path=pdf_path,
                    session_id=document.session_id,
                    document_id=document.document_id,
                    document_name=document.filename,
                )
                embeddings = get_embedding_manager().embed_documents(
                    [c.text for c in extraction.chunks]
                )
                stored_count = vector_store.upsert_chunks(extraction.chunks, embeddings)
                chunks = vector_store.get_document_chunks(
                    document.session_id, document.document_id
                )
                logger.info(
                    "Recovered missing ChromaDB chunks: document_id=%s extracted_chars=%d stored_chunks=%d retrieved_chunks=%d",
                    document.document_id,
                    extraction.extracted_char_count,
                    stored_count,
                    len(chunks),
                )
                if chunks:
                    return chunks

        total_vectors = (
            vector_store.total_vector_count()
            if hasattr(vector_store, "total_vector_count")
            else -1
        )
        logger.error(
            "No indexed chunks found in ChromaDB: document_id=%s session_id=%s collection=%s total_collection_vectors=%d expected_chunks=%d",
            document.document_id,
            document.session_id,
            collection_name,
            total_vectors,
            document.chunk_count,
        )
        raise ValueError(
            "No indexed chunks found for this document. "
            "Temporary vector storage may have been reset after a server restart or deployment—please re-upload or replace this PDF."
        )

    def _reduce_text_tree(
        self,
        llm: Any,
        items: list[str],
        system_instruction: str,
        document_name: str,
        batch_size: int,
    ) -> str:
        """Recursively combine intermediate outputs if they exceed a single reduce pass."""
        from langchain_core.messages import HumanMessage, SystemMessage

        reduce_group_size = max(2, batch_size)
        max_reduce_chars = max(5500, get_settings().summary_max_batch_chars + 2000)
        current = list(items)
        while len(current) > 1 and (
            len(current) > reduce_group_size
            or sum(len(item) for item in current) > max_reduce_chars
        ):
            groups = _group_texts_by_budget(
                current, max_items=reduce_group_size, max_chars=max_reduce_chars
            )
            if len(groups) <= 1:
                break
            next_level: list[str] = []
            for group in groups:
                if len(group) == 1:
                    next_level.append(group[0])
                    continue
                joined = "\n\n---\n\n".join(
                    f"[Intermediate Part {i + 1}]\n{txt}" for i, txt in enumerate(group)
                )
                merged = invoke_llm(
                    llm,
                    [
                        SystemMessage(content=_MAP_SUMMARY_SYSTEM),
                        HumanMessage(
                            content=(
                                f"Document: {document_name}\n"
                                "Combine these intermediate summaries into one concise intermediate summary "
                                "(under 250 words) while preserving all key points and [Page X] citations:\n\n"
                                f"{joined}"
                            )
                        ),
                    ],
                )
                next_level.append(merged)
            current = next_level

        final_input = "\n\n---\n\n".join(
            f"[Batch Summary {i + 1}]\n{txt}" for i, txt in enumerate(current)
        )
        return invoke_llm(
            llm,
            [
                SystemMessage(content=system_instruction),
                HumanMessage(
                    content=(
                        f"Document Name: {document_name}\n\n"
                        f"Intermediate Summaries:\n{final_input}"
                    )
                ),
            ],
        )

    def summarize(
        self,
        document: DocumentMetadata,
        summary_type: SummaryType = SummaryType.COMPLETE,
        batch_size: Optional[int] = None,
    ) -> SummaryResponse:
        """Run controlled batch map-reduce summarization over indexed document chunks."""
        from langchain_core.messages import HumanMessage, SystemMessage

        with _claim_job(document.session_id, document.document_id, summary_type.value):
            settings = get_settings()
            effective_batch_size = batch_size or settings.summary_batch_size
            vector_store = self._get_vector_store()
            llm = self._get_llm()

            chunks = self._load_or_recover_chunks(document, vector_store)

            batches = _build_controlled_batches(
                chunks,
                max_chunks_per_batch=effective_batch_size,
                max_chars_per_batch=settings.summary_max_batch_chars,
            )
            pages_covered = sorted({c.page_number for c in chunks})
            logger.info(
                "Starting %s summary for document=%s chunks=%d batches=%d",
                summary_type.value,
                document.document_id,
                len(chunks),
                len(batches),
            )

            # Map step: summarize each chunk batch independently without exceeding request budgets.
            intermediate_summaries: list[str] = []
            for idx, batch in enumerate(batches, start=1):
                batch_pages = sorted({c.page_number for c in batch})
                page_label = (
                    f"Page {batch_pages[0]}"
                    if len(batch_pages) == 1
                    else f"Pages {batch_pages[0]}-{batch_pages[-1]}"
                )
                batch_text = _format_chunk_batch(batch)
                intermediate = invoke_llm(
                    llm,
                    [
                        SystemMessage(content=_MAP_SUMMARY_SYSTEM),
                        HumanMessage(
                            content=(
                                f"Document: {document.filename} | Batch {idx}/{len(batches)} ({page_label})\n\n"
                                f"Excerpts:\n{batch_text}\n\n"
                                "Produce a concise, factual intermediate summary (under 220 words) "
                                "preserving important details, section context, and [Page X] citations."
                            )
                        ),
                    ],
                )
                intermediate_summaries.append(f"({page_label}) {intermediate}")

            # Reduce step: combine intermediate summaries according to requested SummaryType.
            reduce_prompt = _REDUCE_SUMMARY_PROMPTS[summary_type]
            final_output = self._reduce_text_tree(
                llm=llm,
                items=intermediate_summaries,
                system_instruction=reduce_prompt,
                document_name=document.filename,
                batch_size=effective_batch_size,
            )

            sections: list[SectionSummaryItem] = []
            rendered_content = final_output

            if summary_type == SummaryType.SECTION:
                parsed = parse_json_object(final_output)
                if parsed and isinstance(parsed.get("sections"), list):
                    for raw_sec in parsed["sections"]:
                        if not isinstance(raw_sec, dict):
                            continue
                        title = str(raw_sec.get("title") or "Section").strip()
                        page_range = str(raw_sec.get("page_range") or "").strip()
                        sec_summary = str(raw_sec.get("summary") or "").strip()
                        if sec_summary:
                            sections.append(
                                SectionSummaryItem(
                                    title=title,
                                    page_range=page_range,
                                    summary=sec_summary,
                                )
                            )
                    overview = str(parsed.get("overview") or "").strip()
                    if sections:
                        md_parts = [overview] if overview else []
                        for sec in sections:
                            header = f"### {sec.title}" + (f" ({sec.page_range})" if sec.page_range else "")
                            md_parts.append(f"{header}\n{sec.summary}")
                        rendered_content = "\n\n".join(md_parts)

            return SummaryResponse(
                document_id=document.document_id,
                document_name=document.filename,
                summary_type=summary_type,
                content=rendered_content,
                sections=sections,
                chunks_processed=len(chunks),
                batches_processed=len(batches),
                pages_covered=pages_covered,
            )

    def extract_concepts(
        self,
        document: DocumentMetadata,
        batch_size: Optional[int] = None,
    ) -> ConceptsResponse:
        """Extract topics, concepts, definitions, terminology, and takeaways via batch RAG."""
        from langchain_core.messages import HumanMessage, SystemMessage

        with _claim_job(document.session_id, document.document_id, "concepts"):
            settings = get_settings()
            effective_batch_size = batch_size or settings.summary_batch_size
            vector_store = self._get_vector_store()
            llm = self._get_llm()

            chunks = self._load_or_recover_chunks(document, vector_store)

            batches = _build_controlled_batches(
                chunks,
                max_chunks_per_batch=effective_batch_size,
                max_chars_per_batch=settings.summary_max_batch_chars,
            )

            batch_extractions: list[str] = []
            fallback_topics: list[str] = []
            fallback_concepts: list[ConceptDefinition] = []
            fallback_terms: list[ConceptDefinition] = []
            fallback_takeaways: list[str] = []

            for idx, batch in enumerate(batches, start=1):
                batch_text = _format_chunk_batch(batch)
                raw_json = invoke_llm(
                    llm,
                    [
                        SystemMessage(content=_MAP_CONCEPTS_SYSTEM),
                        HumanMessage(
                            content=(
                                f"Document: {document.filename} | Batch {idx}/{len(batches)}\n\n"
                                f"Excerpts:\n{batch_text}"
                            )
                        ),
                    ],
                )
                batch_extractions.append(raw_json)
                parsed = parse_json_object(raw_json)
                if parsed:
                    fallback_topics.extend(_coerce_str_list(parsed.get("important_topics")))
                    fallback_concepts.extend(_coerce_definitions(parsed.get("key_concepts")))
                    fallback_terms.extend(_coerce_definitions(parsed.get("important_terminology")))
                    fallback_takeaways.extend(_coerce_str_list(parsed.get("main_takeaways")))

            reduce_group_size = max(2, effective_batch_size)
            max_reduce_chars = max(5500, settings.summary_max_batch_chars + 2000)
            current_extractions = list(batch_extractions)
            while len(current_extractions) > 1 and (
                len(current_extractions) > reduce_group_size
                or sum(len(item) for item in current_extractions) > max_reduce_chars
            ):
                groups = _group_texts_by_budget(
                    current_extractions, max_items=reduce_group_size, max_chars=max_reduce_chars
                )
                if len(groups) <= 1:
                    break
                next_level: list[str] = []
                for group in groups:
                    if len(group) == 1:
                        next_level.append(group[0])
                        continue
                    joined = "\n\n---\n\n".join(
                        f"[Batch Extraction {i + 1}]\n{item}" for i, item in enumerate(group)
                    )
                    merged = invoke_llm(
                        llm,
                        [
                            SystemMessage(content=_REDUCE_CONCEPTS_SYSTEM),
                            HumanMessage(
                                content=(
                                    f"Document: {document.filename}\n\n"
                                    f"Batch Extractions:\n{joined}"
                                )
                            ),
                        ],
                    )
                    next_level.append(merged)
                current_extractions = next_level

            combined_input = "\n\n---\n\n".join(
                f"[Batch Extraction {i + 1}]\n{item}" for i, item in enumerate(current_extractions)
            )
            reduced_raw = invoke_llm(
                llm,
                [
                    SystemMessage(content=_REDUCE_CONCEPTS_SYSTEM),
                    HumanMessage(
                        content=(
                            f"Document: {document.filename}\n\n"
                            f"Batch Extractions:\n{combined_input}"
                        )
                    ),
                ],
            )

            reduced_json = parse_json_object(reduced_raw)
            if reduced_json:
                topics = _coerce_str_list(reduced_json.get("important_topics")) or _coerce_str_list(
                    fallback_topics
                )
                concepts = _coerce_definitions(reduced_json.get("key_concepts")) or fallback_concepts
                terms = (
                    _coerce_definitions(reduced_json.get("important_terminology")) or fallback_terms
                )
                takeaways = _coerce_str_list(reduced_json.get("main_takeaways")) or _coerce_str_list(
                    fallback_takeaways
                )
            else:
                topics = _coerce_str_list(fallback_topics)
                concepts = fallback_concepts
                terms = fallback_terms
                takeaways = _coerce_str_list(fallback_takeaways)
                if not any([topics, concepts, terms, takeaways]) and reduced_raw.strip():
                    takeaways = [reduced_raw.strip()]

            return ConceptsResponse(
                document_id=document.document_id,
                document_name=document.filename,
                important_topics=topics,
                key_concepts=concepts,
                important_terminology=terms,
                main_takeaways=takeaways,
                chunks_processed=len(chunks),
                batches_processed=len(batches),
            )


def get_summarizer_service() -> SummarizerService:
    """Return default SummarizerService instance."""
    return SummarizerService()
