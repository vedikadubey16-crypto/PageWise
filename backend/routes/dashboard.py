"""Protected Dashboard API routes scoped strictly to the authenticated user."""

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

from backend.dependencies import get_owned_document, require_authenticated_user
from backend.models.auth_schemas import (
    DashboardOverviewResponse,
    DashboardStats,
    UserPublic,
)
from backend.models.schemas import (
    ChatHistoryResponse,
    ChatMessage,
    ChatRequest,
    ChatResponse,
    ConceptsRequest,
    ConceptsResponse,
    DeleteDocumentResponse,
    DocumentMetadata,
    SummaryRequest,
    SummaryResponse,
)
from backend.routes.upload import _validate_pdf_upload, process_document_pipeline
from backend.services.auth_store import get_auth_store
from backend.services.llm_client import LLMConfigurationError, LLMInvocationError
from backend.services.rag_pipeline import get_rag_pipeline
from backend.services.session_store import get_session_store
from backend.services.summarizer import get_summarizer_service
from backend.services.vector_store import get_vector_store

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


def _user_session_id(user: UserPublic) -> str:
    return f"user_{user.user_id}"


@router.get("/overview", response_model=DashboardOverviewResponse)
def get_dashboard_overview(
    user: UserPublic = Depends(require_authenticated_user),
) -> DashboardOverviewResponse:
    """Return authenticated user's documents, real usage stats, and real activity."""
    session_id = _user_session_id(user)
    session_store = get_session_store()
    auth_store = get_auth_store()

    docs = session_store.list_documents(session_id)
    activities = auth_store.list_activities(user.user_id, limit=25)

    summaries_count = sum(1 for a in activities if a.activity_type == "AI Summary")
    questions_count = sum(1 for a in activities if a.activity_type == "Chat Q&A")
    concepts_count = sum(1 for a in activities if a.activity_type == "Key Concepts")

    stats = DashboardStats(
        documents_count=len(docs),
        indexed_documents=sum(1 for d in docs if d.status.value == "indexed"),
        total_pages=sum(d.page_count for d in docs),
        total_chunks=sum(d.chunk_count for d in docs),
        summaries_generated=summaries_count,
        questions_asked=questions_count,
        concepts_extracted=concepts_count,
    )

    return DashboardOverviewResponse(
        user=user,
        session_id=session_id,
        stats=stats,
        recent_activity=activities,
        documents=[d.model_dump(mode="json") for d in docs],
    )


@router.post(
    "/documents/upload",
    response_model=DocumentMetadata,
    status_code=status.HTTP_201_CREATED,
)
async def dashboard_upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    process_async: bool = Query(default=True),
    user: UserPublic = Depends(require_authenticated_user),
) -> DocumentMetadata:
    """Upload and index a PDF strictly under the authenticated user's partition."""
    content = await file.read()
    clean_name = _validate_pdf_upload(file.filename or "document.pdf", content)

    session_id = _user_session_id(user)
    document_id = uuid4().hex
    store = get_session_store()
    pdf_path = store.save_pdf_bytes(session_id, document_id, content)

    initial_doc = DocumentMetadata(
        document_id=document_id,
        session_id=session_id,
        filename=clean_name,
        file_size_bytes=len(content),
    )
    store.upsert_document(initial_doc)
    get_auth_store().record_activity(
        user_id=user.user_id,
        document_id=document_id,
        document_name=clean_name,
        activity_type="Uploaded PDF",
        detail=f"{len(content) // 1024 or 1} KB",
    )

    if process_async:
        background_tasks.add_task(
            process_document_pipeline,
            session_id,
            document_id,
            pdf_path,
            clean_name,
        )
        return initial_doc

    return process_document_pipeline(session_id, document_id, pdf_path, clean_name)


@router.get("/documents/{document_id}/status", response_model=DocumentMetadata)
def dashboard_document_status(
    document_id: str,
    user: UserPublic = Depends(require_authenticated_user),
) -> DocumentMetadata:
    return get_owned_document(_user_session_id(user), document_id)


@router.delete("/documents/{document_id}", response_model=DeleteDocumentResponse)
def dashboard_delete_document(
    document_id: str,
    user: UserPublic = Depends(require_authenticated_user),
) -> DeleteDocumentResponse:
    session_id = _user_session_id(user)
    doc = get_owned_document(session_id, document_id)
    removed_chunks = get_vector_store().delete_document_chunks(session_id, document_id)
    deleted = get_session_store().delete_document(session_id, document_id)
    get_auth_store().record_activity(
        user_id=user.user_id,
        document_id=document_id,
        document_name=doc.filename,
        activity_type="Deleted Document",
        detail=f"Removed {removed_chunks} chunks",
    )
    return DeleteDocumentResponse(
        document_id=document_id,
        deleted=deleted,
        message=f"Document deleted along with {removed_chunks} indexed chunks.",
    )


@router.post("/chat", response_model=ChatResponse)
def dashboard_chat(
    payload: ChatRequest,
    user: UserPublic = Depends(require_authenticated_user),
) -> ChatResponse:
    session_id = _user_session_id(user)
    document = get_owned_document(session_id, payload.document_id, require_indexed=True)
    store = get_session_store()
    history = store.get_chat_history(session_id, payload.document_id)

    try:
        resp = get_rag_pipeline().answer_question(
            document=document,
            question=payload.question,
            history=history,
            top_k=payload.top_k,
            include_history=payload.include_history,
        )
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except LLMInvocationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    store.append_chat_messages(
        session_id,
        payload.document_id,
        [
            ChatMessage(role="user", content=payload.question.strip()),
            ChatMessage(role="assistant", content=resp.answer, sources=resp.sources),
        ],
    )
    get_auth_store().record_activity(
        user_id=user.user_id,
        document_id=document.document_id,
        document_name=document.filename,
        activity_type="Chat Q&A",
        detail=payload.question.strip()[:80],
    )
    return resp


@router.get("/chat/{document_id}/history", response_model=ChatHistoryResponse)
def dashboard_chat_history(
    document_id: str,
    user: UserPublic = Depends(require_authenticated_user),
) -> ChatHistoryResponse:
    session_id = _user_session_id(user)
    get_owned_document(session_id, document_id)
    return ChatHistoryResponse(
        session_id=session_id,
        document_id=document_id,
        messages=get_session_store().get_chat_history(session_id, document_id),
    )


@router.post("/summary", response_model=SummaryResponse)
def dashboard_summary(
    payload: SummaryRequest,
    user: UserPublic = Depends(require_authenticated_user),
) -> SummaryResponse:
    session_id = _user_session_id(user)
    document = get_owned_document(session_id, payload.document_id, require_indexed=True)
    try:
        res = get_summarizer_service().summarize(
            document=document,
            summary_type=payload.summary_type,
            batch_size=payload.batch_size,
        )
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except LLMInvocationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    get_session_store().save_summary_response(session_id, res)
    get_auth_store().record_activity(
        user_id=user.user_id,
        document_id=document.document_id,
        document_name=document.filename,
        activity_type="AI Summary",
        detail=f"{payload.summary_type.value} summary",
    )
    return res


@router.post("/concepts", response_model=ConceptsResponse)
def dashboard_concepts(
    payload: ConceptsRequest,
    user: UserPublic = Depends(require_authenticated_user),
) -> ConceptsResponse:
    session_id = _user_session_id(user)
    document = get_owned_document(session_id, payload.document_id, require_indexed=True)
    try:
        res = get_summarizer_service().extract_concepts(
            document=document,
            batch_size=payload.batch_size,
        )
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except LLMInvocationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    get_session_store().save_concepts_response(session_id, res)
    get_auth_store().record_activity(
        user_id=user.user_id,
        document_id=document.document_id,
        document_name=document.filename,
        activity_type="Key Concepts",
        detail=f"{len(res.key_concepts)} concepts extracted",
    )
    return res
