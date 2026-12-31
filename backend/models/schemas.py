"""Shared Pydantic schemas for documents, retrieval, Q&A, and summarization."""

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class DocumentStatus(str, Enum):
    """Lifecycle states of an uploaded PDF."""

    PENDING = "pending"
    EXTRACTING = "extracting"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    INDEXED = "indexed"
    FAILED = "failed"


class SummaryType(str, Enum):
    """Supported RAG summarization modes."""

    COMPLETE = "complete"
    SECTION = "section"
    SHORT = "short"
    DETAILED = "detailed"
    IMPORTANT_POINTS = "important_points"


class DocumentMetadata(BaseModel):
    """Session-scoped metadata for an uploaded PDF."""

    document_id: str
    session_id: str
    filename: str
    file_size_bytes: int
    page_count: int = 0
    chunk_count: int = 0
    status: DocumentStatus = DocumentStatus.PENDING
    status_message: str = "Queued for processing"
    error_detail: Optional[str] = None
    pdf_title: Optional[str] = None
    pdf_author: Optional[str] = None
    uploaded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    processed_at: Optional[datetime] = None


class DocumentListResponse(BaseModel):
    """List of documents belonging to the current session."""

    session_id: str
    documents: list[DocumentMetadata]


class DeleteDocumentResponse(BaseModel):
    """Confirmation of document removal."""

    document_id: str
    deleted: bool
    message: str


class DirectUploadInitRequest(BaseModel):
    """Request a presigned direct-to-storage PDF upload URL."""

    filename: str = Field(..., min_length=1, max_length=255)
    file_size_bytes: int = Field(..., gt=0)


class DirectUploadInitResponse(BaseModel):
    """Presigned direct upload details bypassing serverless body-size caps."""

    document_id: str
    storage_path: str
    signed_url: str
    token: str = ""
    method: str = "PUT"
    max_upload_size_mb: int


class DirectUploadCompleteRequest(BaseModel):
    """Notify backend to validate, extract, embed, and index an uploaded storage PDF."""

    document_id: str = Field(..., min_length=8, max_length=128)
    filename: str = Field(..., min_length=1, max_length=255)
    storage_path: str = Field(..., min_length=3, max_length=512)
    file_size_bytes: int = Field(..., gt=0)
    process_async: bool = True


class SourceReference(BaseModel):
    """Citation referencing a retrieved chunk from the PDF."""

    document_id: str
    document_name: str
    page_number: int
    chunk_id: str
    chunk_index: int
    score: float
    excerpt: str


class ChatMessage(BaseModel):
    """Single message in a session chat history."""

    role: str = Field(..., pattern="^(user|assistant)$")
    content: str
    sources: list[SourceReference] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ChatRequest(BaseModel):
    """Payload to ask a question against a session-scoped document."""

    document_id: str
    question: str = Field(..., min_length=1, max_length=4000)
    top_k: Optional[int] = Field(default=None, ge=1, le=20)
    include_history: bool = True


class ChatResponse(BaseModel):
    """Grounded answer with retrieved page citations."""

    document_id: str
    document_name: str
    question: str
    answer: str
    sources: list[SourceReference]
    sufficient_context: bool = True


class ChatHistoryResponse(BaseModel):
    """Stored chat history for a document in the current session."""

    session_id: str
    document_id: str
    messages: list[ChatMessage]


class SummaryRequest(BaseModel):
    """Request payload for RAG-based document summarization."""

    document_id: str
    summary_type: SummaryType = SummaryType.COMPLETE
    batch_size: Optional[int] = Field(default=None, ge=1, le=20)


class SectionSummaryItem(BaseModel):
    """Individual chapter or section summary block."""

    title: str
    page_range: str
    summary: str


class SummaryResponse(BaseModel):
    """Structured output from the RAG map-reduce summarization pipeline."""

    document_id: str
    document_name: str
    summary_type: SummaryType
    content: str
    sections: list[SectionSummaryItem] = Field(default_factory=list)
    chunks_processed: int
    batches_processed: int
    pages_covered: list[int] = Field(default_factory=list)


class ConceptDefinition(BaseModel):
    """Key concept and its document-grounded definition."""

    term: str
    definition: str
    pages: list[int] = Field(default_factory=list)


class ConceptsRequest(BaseModel):
    """Request payload for extracting key concepts and takeaways."""

    document_id: str
    batch_size: Optional[int] = Field(default=None, ge=1, le=20)


class ConceptsResponse(BaseModel):
    """Extracted topics, concepts, terminology, and takeaways grounded in the PDF."""

    document_id: str
    document_name: str
    important_topics: list[str]
    key_concepts: list[ConceptDefinition]
    important_terminology: list[ConceptDefinition]
    main_takeaways: list[str]
    chunks_processed: int
    batches_processed: int


class HealthResponse(BaseModel):
    """Safe backend health and configuration overview (never exposes API keys)."""

    status: str
    app_name: str
    version: str
    llm_provider: str = "groq"
    groq_configured: bool
    groq_model: str
    embedding_model: str
    chunk_size: int
    chunk_overlap: int
    retrieval_top_k: int
    summary_batch_size: int
    supabase_configured: bool = False
    supabase_schema_ready: bool = False
