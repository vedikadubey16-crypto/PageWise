"""Document upload, status, listing, replacement, and deletion routes."""

from datetime import datetime, timezone
import gc
import logging
from pathlib import Path
import threading
from typing import Optional
from uuid import uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    status,
)

from backend.config import get_settings
from backend.database.supabase_client import SupabaseConfigurationError, SupabaseConnectionError
from backend.dependencies import get_owned_document, require_session_id
from backend.models.schemas import (
    DeleteDocumentResponse,
    DirectUploadCompleteRequest,
    DirectUploadInitRequest,
    DirectUploadInitResponse,
    DocumentListResponse,
    DocumentMetadata,
    DocumentStatus,
)
from backend.services.auth_store import get_auth_store
from backend.services.embedding_manager import get_embedding_manager
from backend.services.pdf_processor import PDFProcessingError, extract_and_chunk_pdf
from backend.services.session_store import get_session_store
from backend.services.storage_service import StorageServiceError, SupabasePDFStorage
from backend.services.vector_store import get_vector_store
from backend.utils.text_utils import sanitize_filename

router = APIRouter(prefix="/api/documents", tags=["documents"])
logger = logging.getLogger("pagewise.upload")
_INDEXING_SEMAPHORE = threading.BoundedSemaphore(1)


def _validate_pdf_filename_and_size(filename: str, file_size_bytes: int) -> str:
    settings = get_settings()
    clean_name = sanitize_filename(filename)
    if not clean_name.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF files (.pdf) are supported.",
        )
    if file_size_bytes <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded PDF file is empty.",
        )
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if file_size_bytes > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"PDF exceeds the {settings.max_upload_size_mb} MB limit.",
        )
    return clean_name


def _validate_pdf_upload(filename: str, content: bytes) -> str:
    """Validate uploaded PDF extension, magic bytes, and size limit."""
    clean_name = _validate_pdf_filename_and_size(filename, len(content))
    if not content.lstrip()[:5].startswith(b"%PDF-"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content does not appear to be a valid PDF.",
        )
    return clean_name


def prepare_direct_upload(
    session_id: str, payload: DirectUploadInitRequest
) -> DirectUploadInitResponse:
    """Create a presigned Supabase Storage URL for direct PDF upload bypassing serverless body caps."""
    _validate_pdf_filename_and_size(payload.filename, payload.file_size_bytes)
    storage = SupabasePDFStorage()
    if not storage.is_available:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Direct-to-storage PDF upload requires Supabase Storage configuration.",
        )
    document_id = uuid4().hex
    try:
        target = storage.create_signed_upload(session_id, document_id)
    except StorageServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    return DirectUploadInitResponse(
        document_id=target.document_id,
        storage_path=target.storage_path,
        signed_url=target.signed_url,
        token=target.token,
        method="PUT",
        max_upload_size_mb=get_settings().max_upload_size_mb,
    )


def complete_direct_upload(
    session_id: str,
    payload: DirectUploadCompleteRequest,
    background_tasks: BackgroundTasks,
    *,
    user_id: Optional[str] = None,
) -> DocumentMetadata:
    """Fetch a direct-uploaded PDF from storage, validate it, and run the RAG indexing pipeline."""
    expected_path = SupabasePDFStorage.object_path(session_id, payload.document_id)
    if payload.storage_path != expected_path:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: invalid storage path for the active session.",
        )

    storage = SupabasePDFStorage()
    if not storage.is_available:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Persistent PDF storage is not available.",
        )
    try:
        content = storage.download_pdf_bytes(session_id, payload.document_id)
    except StorageServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    clean_name = _validate_pdf_upload(payload.filename, content)
    store = get_session_store()
    pdf_path = store.save_pdf_bytes(session_id, payload.document_id, content)

    initial_doc = DocumentMetadata(
        document_id=payload.document_id,
        session_id=session_id,
        filename=clean_name,
        file_size_bytes=len(content),
        status=DocumentStatus.PENDING,
        status_message="Uploaded. Queued for text extraction and indexing...",
    )
    store.upsert_document(initial_doc)
    if user_id:
        get_auth_store().record_activity(
            user_id=user_id,
            document_id=payload.document_id,
            document_name=clean_name,
            activity_type="Uploaded PDF",
            detail=f"{len(content) // 1024 or 1} KB",
        )

    if payload.process_async and not get_settings().is_vercel:
        background_tasks.add_task(
            process_document_pipeline,
            session_id,
            payload.document_id,
            pdf_path,
            clean_name,
        )
        return initial_doc

    return process_document_pipeline(session_id, payload.document_id, pdf_path, clean_name)


def recover_pdf_for_retry(session_id: str, document_id: str, store) -> Path:
    """Resolve local PDF path or recover bytes from Supabase Storage after ephemeral restarts."""
    pdf_path = store.pdf_path(session_id, document_id)
    if pdf_path.exists():
        return pdf_path
    storage = SupabasePDFStorage()
    if storage.is_available:
        try:
            recovered = storage.download_pdf_bytes(session_id, document_id)
            return store.save_pdf_bytes(session_id, document_id, recovered)
        except StorageServiceError:
            pass
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Source PDF file is no longer available on disk (e.g. after an ephemeral server restart). Please delete and re-upload the PDF.",
    )


def process_document_pipeline(
    session_id: str,
    document_id: str,
    pdf_path: Path,
    filename: str,
) -> DocumentMetadata:
    """Run extraction, cleaning, chunking, embedding, and ChromaDB indexing."""
    store = get_session_store()

    doc = store.get_document(session_id, document_id)
    if doc is None:
        raise RuntimeError(f"Document {document_id} missing from session store.")

    try:
        logger.info("Starting PDF processing pipeline: document_id=%s session_id=%s", document_id, session_id)
        doc = doc.model_copy(
            update={
                "status": DocumentStatus.EXTRACTING,
                "status_message": "Extracting and cleaning PDF text...",
                "error_detail": None,
            }
        )
        store.upsert_document(doc)

        extraction = extract_and_chunk_pdf(
            pdf_path=pdf_path,
            session_id=session_id,
            document_id=document_id,
            document_name=filename,
        )

        doc = doc.model_copy(
            update={
                "status": DocumentStatus.CHUNKING,
                "status_message": f"Prepared {len(extraction.chunks)} chunks across {extraction.page_count} pages.",
                "page_count": extraction.page_count,
                "chunk_count": len(extraction.chunks),
                "pdf_title": extraction.pdf_title,
                "pdf_author": extraction.pdf_author,
            }
        )
        store.upsert_document(doc)

        doc = doc.model_copy(
            update={
                "status": DocumentStatus.EMBEDDING,
                "status_message": "Generating embeddings and indexing in ChromaDB...",
            }
        )
        store.upsert_document(doc)

        embedder = get_embedding_manager()
        vector_store = get_vector_store()
        with _INDEXING_SEMAPHORE:
            logger.info(
                "Generating embeddings: document_id=%s chunks=%d model=%s",
                document_id,
                len(extraction.chunks),
                embedder.model_name,
            )
            embeddings = embedder.embed_documents([c.text for c in extraction.chunks])
            if len(embeddings) != len(extraction.chunks):
                raise RuntimeError(
                    f"Embedding count mismatch for document_id={document_id}: expected {len(extraction.chunks)}, got {len(embeddings)}."
                )

            # Clear any partial/stale chunks for this document before idempotent upsert.
            vector_store.delete_document_chunks(session_id, document_id)
            stored_count = vector_store.upsert_chunks(extraction.chunks, embeddings)
            verified_count = vector_store.count_document_chunks(session_id, document_id)
            del embeddings
            gc.collect()

        logger.info(
            "Indexing complete: document_id=%s session_id=%s collection=%s extracted_chars=%d chunk_count=%d stored_chunks=%d verified_chunks=%d",
            document_id,
            session_id,
            vector_store.collection_name,
            extraction.extracted_char_count,
            len(extraction.chunks),
            stored_count,
            verified_count,
        )
        if stored_count != len(extraction.chunks) or verified_count < len(extraction.chunks):
            raise RuntimeError(
                f"ChromaDB verification failed: expected {len(extraction.chunks)} chunks, stored {stored_count}, verified {verified_count} for document_id={document_id}."
            )

        doc = doc.model_copy(
            update={
                "status": DocumentStatus.INDEXED,
                "status_message": "Ready for Q&A, summarization, and concept extraction.",
                "processed_at": datetime.now(timezone.utc),
            }
        )
        return store.upsert_document(doc)

    except (SupabaseConfigurationError, SupabaseConnectionError) as exc:
        logger.exception(
            "Database failure during PDF indexing for document_id=%s: %s",
            document_id,
            exc,
        )
        raise
    except PDFProcessingError as exc:
        logger.warning("PDF processing failed for document_id=%s: %s", document_id, exc)
        doc = doc.model_copy(
            update={
                "status": DocumentStatus.FAILED,
                "status_message": "PDF processing failed.",
                "error_detail": str(exc),
            }
        )
        return store.upsert_document(doc)
    except Exception as exc:
        logger.exception("Unexpected error while indexing PDF document_id=%s: %s", document_id, exc)
        doc = doc.model_copy(
            update={
                "status": DocumentStatus.FAILED,
                "status_message": "Unexpected error while indexing PDF.",
                "error_detail": str(exc),
            }
        )
        try:
            return store.upsert_document(doc)
        except Exception as persist_exc:
            logger.exception(
                "Unable to persist FAILED state for document_id=%s: %s",
                document_id,
                persist_exc,
            )
            return doc


@router.post(
    "/upload",
    response_model=DocumentMetadata,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    process_async: bool = Query(default=True),
    session_id: str = Depends(require_session_id),
) -> DocumentMetadata:
    """Upload a PDF and index it into the current session's ChromaDB partition."""
    content = await file.read()
    clean_name = _validate_pdf_upload(file.filename or "document.pdf", content)

    document_id = uuid4().hex
    store = get_session_store()
    pdf_path = store.save_pdf_bytes(session_id, document_id, content)
    SupabasePDFStorage().upload_pdf_bytes(session_id, document_id, content)

    initial_doc = DocumentMetadata(
        document_id=document_id,
        session_id=session_id,
        filename=clean_name,
        file_size_bytes=len(content),
        status=DocumentStatus.PENDING,
        status_message="Uploaded. Queued for text extraction and indexing...",
    )
    store.upsert_document(initial_doc)

    if process_async and not get_settings().is_vercel:
        background_tasks.add_task(
            process_document_pipeline,
            session_id,
            document_id,
            pdf_path,
            clean_name,
        )
        return initial_doc

    return process_document_pipeline(session_id, document_id, pdf_path, clean_name)


@router.post("/upload-url", response_model=DirectUploadInitResponse)
def init_direct_upload(
    payload: DirectUploadInitRequest,
    session_id: str = Depends(require_session_id),
) -> DirectUploadInitResponse:
    """Prepare a presigned direct-to-storage upload URL for large PDFs."""
    return prepare_direct_upload(session_id, payload)


@router.post(
    "/process-storage",
    response_model=DocumentMetadata,
    status_code=status.HTTP_201_CREATED,
)
def process_storage_upload(
    payload: DirectUploadCompleteRequest,
    background_tasks: BackgroundTasks,
    session_id: str = Depends(require_session_id),
) -> DocumentMetadata:
    """Validate and index a PDF uploaded directly to persistent storage."""
    return complete_direct_upload(session_id, payload, background_tasks)


@router.get("", response_model=DocumentListResponse)
def list_documents(session_id: str = Depends(require_session_id)) -> DocumentListResponse:
    """List all uploaded PDFs belonging to the current session."""
    store = get_session_store()
    return DocumentListResponse(
        session_id=session_id,
        documents=store.list_documents(session_id),
    )


@router.get("/{document_id}", response_model=DocumentMetadata)
def get_document(
    document_id: str,
    session_id: str = Depends(require_session_id),
) -> DocumentMetadata:
    """Get metadata for a specific document in the current session."""
    return get_owned_document(session_id, document_id)


@router.get("/{document_id}/status", response_model=DocumentMetadata)
def get_document_status(
    document_id: str,
    session_id: str = Depends(require_session_id),
) -> DocumentMetadata:
    """Poll processing status for an uploaded document."""
    return get_owned_document(session_id, document_id)


@router.put("/{document_id}/replace", response_model=DocumentMetadata)
async def replace_document(
    document_id: str,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    process_async: bool = Query(default=True),
    session_id: str = Depends(require_session_id),
) -> DocumentMetadata:
    """Replace an existing PDF in the current session and re-index its chunks."""
    existing = get_owned_document(session_id, document_id)
    content = await file.read()
    clean_name = _validate_pdf_upload(file.filename or existing.filename, content)

    store = get_session_store()
    vector_store = get_vector_store()

    # Clear old vectors, summaries, & chat history before indexing replacement PDF.
    vector_store.delete_document_chunks(session_id, document_id)
    store.clear_chat_history(session_id, document_id)
    store.clear_summaries(session_id, document_id)
    pdf_path = store.save_pdf_bytes(session_id, document_id, content)
    SupabasePDFStorage().upload_pdf_bytes(session_id, document_id, content)

    reset_doc = DocumentMetadata(
        document_id=document_id,
        session_id=session_id,
        filename=clean_name,
        file_size_bytes=len(content),
        status=DocumentStatus.PENDING,
        status_message="Replacement uploaded. Re-indexing document...",
    )
    store.upsert_document(reset_doc)

    if process_async and not get_settings().is_vercel:
        background_tasks.add_task(
            process_document_pipeline,
            session_id,
            document_id,
            pdf_path,
            clean_name,
        )
        return reset_doc

    return process_document_pipeline(session_id, document_id, pdf_path, clean_name)


@router.post("/{document_id}/retry", response_model=DocumentMetadata)
def retry_document_indexing(
    document_id: str,
    background_tasks: BackgroundTasks,
    process_async: bool = Query(default=True),
    session_id: str = Depends(require_session_id),
) -> DocumentMetadata:
    """Safely retry indexing for a failed or stalled PDF whose file still exists on disk."""
    existing = get_owned_document(session_id, document_id)
    store = get_session_store()
    pdf_path = recover_pdf_for_retry(session_id, document_id, store)

    get_vector_store().delete_document_chunks(session_id, document_id)
    queued_doc = existing.model_copy(
        update={
            "status": DocumentStatus.PENDING,
            "status_message": "Retrying extraction and indexing...",
            "error_detail": None,
            "processed_at": None,
        }
    )
    store.upsert_document(queued_doc)

    if process_async and not get_settings().is_vercel:
        background_tasks.add_task(
            process_document_pipeline,
            session_id,
            document_id,
            pdf_path,
            existing.filename,
        )
        return queued_doc

    return process_document_pipeline(session_id, document_id, pdf_path, existing.filename)


@router.delete("/{document_id}", response_model=DeleteDocumentResponse)
def delete_document(
    document_id: str,
    session_id: str = Depends(require_session_id),
) -> DeleteDocumentResponse:
    """Delete a PDF, its session metadata, chat history, and ChromaDB chunks."""
    get_owned_document(session_id, document_id)
    store = get_session_store()
    vector_store = get_vector_store()

    removed_chunks = vector_store.delete_document_chunks(session_id, document_id)
    deleted = store.delete_document(session_id, document_id)
    SupabasePDFStorage().delete_pdf_object(session_id, document_id)

    return DeleteDocumentResponse(
        document_id=document_id,
        deleted=deleted,
        message=f"Document deleted along with {removed_chunks} indexed chunks.",
    )
