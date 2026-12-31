"""Protected Dashboard API routes scoped strictly to the authenticated user."""

from datetime import datetime, timezone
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
from backend.dependencies import get_owned_document, require_authenticated_user
from backend.models.auth_schemas import (
    ActivityDetailResponse,
    ActivityEntry,
    DashboardOverviewResponse,
    DashboardStats,
    UserPublic,
)
from backend.models.quiz_schemas import QuizRecord, QuizStatus
from backend.models.schemas import (
    ChatHistoryResponse,
    ChatMessage,
    ChatRequest,
    ChatResponse,
    ConceptsRequest,
    ConceptsResponse,
    DeleteDocumentResponse,
    DirectUploadCompleteRequest,
    DirectUploadInitRequest,
    DirectUploadInitResponse,
    DocumentMetadata,
    DocumentStatus,
    SummaryRequest,
    SummaryResponse,
)
from backend.routes.quiz import _to_public_view
from backend.routes.upload import (
    _validate_pdf_upload,
    complete_direct_upload,
    prepare_direct_upload,
    process_document_pipeline,
    recover_pdf_for_retry,
)
from backend.services.auth_store import get_auth_store
from backend.services.storage_service import SupabasePDFStorage
from backend.services.llm_client import (
    LLMConfigurationError,
    LLMInvocationError,
    raise_http_for_llm_error,
)
from backend.services.quiz_evaluator import build_results_from_record
from backend.services.quiz_store import get_quiz_store
from backend.services.rag_pipeline import get_rag_pipeline
from backend.services.session_store import get_session_store
from backend.services.summarizer import SummaryInProgressError, get_summarizer_service
from backend.services.vector_store import get_vector_store

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

_SUMMARY_TYPE_LABELS = {
    "complete": "Complete Summary",
    "section": "Chapter / Section Summary",
    "short": "Short Summary",
    "detailed": "Detailed Summary",
    "important_points": "Important Points Summary",
}


def _user_session_id(user: UserPublic) -> str:
    return f"user_{user.user_id}"


def _extract_summary_type(detail: str) -> Optional[str]:
    lower = (detail or "").strip().lower()
    for key in ("important_points", "complete", "section", "short", "detailed"):
        if lower.startswith(key):
            return key
    return None


def _as_utc(dt: Optional[datetime]) -> datetime:
    if dt is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _resolve_quiz_for_activity(
    entry: ActivityEntry,
    quizzes: list[QuizRecord],
    quizzes_by_id: dict[str, QuizRecord],
) -> Optional[QuizRecord]:
    if entry.activity_id.startswith("quizres_"):
        return quizzes_by_id.get(entry.activity_id[len("quizres_") :])
    if entry.activity_id.startswith("quizgen_"):
        return quizzes_by_id.get(entry.activity_id[len("quizgen_") :])

    doc_quizzes = [q for q in quizzes if q.document_id == entry.document_id]
    if not doc_quizzes:
        return None

    target_ts = _as_utc(entry.timestamp)
    if entry.activity_type == "Completed Quiz":
        submitted = [q for q in doc_quizzes if q.status == QuizStatus.SUBMITTED]
        if not submitted:
            return None
        detail_lower = (entry.detail or "").lower()
        score_matches = [
            q
            for q in submitted
            if q.score is not None and f"score {q.score}/{q.total_questions}" in detail_lower
        ]
        pool = score_matches or submitted
        return min(
            pool,
            key=lambda q: abs((_as_utc(q.submitted_at or q.created_at) - target_ts).total_seconds()),
        )

    return min(
        doc_quizzes,
        key=lambda q: abs((_as_utc(q.created_at) - target_ts).total_seconds()),
    )


def _enrich_activities_for_user(
    user_id: str,
    session_id: str,
    raw_activities: list[ActivityEntry],
    docs: Optional[list[DocumentMetadata]] = None,
) -> list[ActivityEntry]:
    session_store = get_session_store()
    doc_list = docs if docs is not None else session_store.list_documents(session_id)
    docs_by_id = {d.document_id: d for d in doc_list}

    quizzes = get_quiz_store().list_quizzes(user_id)
    quizzes_by_id = {q.quiz_id: q for q in quizzes}

    completed_quiz_ids_in_feed: set[str] = set()
    resolved_quiz_map: dict[str, Optional[QuizRecord]] = {}
    for entry in raw_activities:
        if entry.activity_type in ("Completed Quiz", "Generated Quiz"):
            q = _resolve_quiz_for_activity(entry, quizzes, quizzes_by_id)
            resolved_quiz_map[entry.activity_id] = q
            if q is not None and entry.activity_type == "Completed Quiz":
                completed_quiz_ids_in_feed.add(q.quiz_id)

    summary_rows_cache: dict[str, list[dict]] = {}

    def _get_doc_summaries(doc_id: str) -> list[dict]:
        if doc_id not in summary_rows_cache:
            summary_rows_cache[doc_id] = [
                row
                for row in session_store.list_summaries(session_id, doc_id)
                if row.get("summary_type") != "concepts" and str(row.get("content") or "").strip()
            ]
        return summary_rows_cache[doc_id]

    enriched: list[ActivityEntry] = []
    for entry in raw_activities:
        if entry.activity_type == "Key Concepts":
            continue

        doc = docs_by_id.get(entry.document_id)

        if entry.activity_type in ("Completed Quiz", "Generated Quiz"):
            quiz = resolved_quiz_map.get(entry.activity_id)
            if (
                entry.activity_type == "Generated Quiz"
                and quiz is not None
                and quiz.quiz_id in completed_quiz_ids_in_feed
            ):
                # Avoid duplicate row when a Completed Quiz row already exists for the same quiz_id
                continue

            if quiz is not None:
                is_done = quiz.status == QuizStatus.SUBMITTED and quiz.score is not None
                score_text = (
                    f"{quiz.score}/{quiz.total_questions} ({quiz.percentage:.0f}%)"
                    if is_done and quiz.percentage is not None
                    else "In Progress"
                )
                enriched.append(
                    entry.model_copy(
                        update={
                            "title": quiz.title,
                            "activity_type": "Quiz" if is_done else "Quiz (In Progress)",
                            "resource_id": quiz.quiz_id,
                            "score_display": score_text,
                            "can_open": True,
                            "unavailable_reason": None,
                        }
                    )
                )
            else:
                enriched.append(
                    entry.model_copy(
                        update={
                            "title": f"Quiz — {entry.document_name}",
                            "activity_type": "Quiz",
                            "resource_id": None,
                            "score_display": entry.detail if "score" in (entry.detail or "").lower() else None,
                            "can_open": False,
                            "unavailable_reason": "This quiz is no longer available (its document may have been deleted).",
                        }
                    )
                )
            continue

        if entry.activity_type == "AI Summary":
            requested_type = _extract_summary_type(entry.detail)
            rows = _get_doc_summaries(entry.document_id) if doc is not None else []
            matched_row = None
            if rows:
                if requested_type is not None:
                    matched_row = next(
                        (r for r in rows if r.get("summary_type") == requested_type),
                        None,
                    )
                else:
                    matched_row = rows[0]
            resolved_type = (
                str(matched_row.get("summary_type"))
                if matched_row is not None
                else requested_type
            )
            label = _SUMMARY_TYPE_LABELS.get(resolved_type or "", "PDF Summary")
            available = doc is not None and matched_row is not None
            enriched.append(
                entry.model_copy(
                    update={
                        "title": f"{label} — {entry.document_name}",
                        "activity_type": "PDF Summary",
                        "resource_id": resolved_type,
                        "score_display": None,
                        "can_open": available,
                        "unavailable_reason": (
                            None
                            if available
                            else "This summary is unavailable because the document or saved summary was removed."
                        ),
                    }
                )
            )
            continue

        if entry.activity_type == "Chat Q&A":
            available = doc is not None
            enriched.append(
                entry.model_copy(
                    update={
                        "title": f"Chat Session — {entry.document_name}",
                        "activity_type": "Chat / Q&A",
                        "resource_id": entry.document_id if available else None,
                        "score_display": None,
                        "can_open": available,
                        "unavailable_reason": (
                            None
                            if available
                            else "This conversation is unavailable because the PDF document was deleted."
                        ),
                    }
                )
            )
            continue

        if entry.activity_type == "Uploaded PDF":
            available = doc is not None
            enriched.append(
                entry.model_copy(
                    update={
                        "title": entry.document_name,
                        "activity_type": "Uploaded PDF",
                        "resource_id": entry.document_id if available else None,
                        "score_display": None,
                        "can_open": available,
                        "unavailable_reason": (
                            None
                            if available
                            else "This document is no longer in your library."
                        ),
                    }
                )
            )
            continue

        enriched.append(
            entry.model_copy(
                update={
                    "title": entry.document_name,
                    "can_open": False,
                    "unavailable_reason": (
                        "This document was deleted."
                        if entry.activity_type == "Deleted Document"
                        else "Details are unavailable for this activity."
                    ),
                }
            )
        )

    return enriched


@router.get("/overview", response_model=DashboardOverviewResponse)
def get_dashboard_overview(
    user: UserPublic = Depends(require_authenticated_user),
) -> DashboardOverviewResponse:
    """Return authenticated user's documents, real usage stats, and real activity."""
    session_id = _user_session_id(user)
    session_store = get_session_store()
    auth_store = get_auth_store()

    docs = session_store.list_documents(session_id)
    raw_activities = auth_store.list_activities(user.user_id, limit=30)

    summaries_count = sum(1 for a in raw_activities if a.activity_type == "AI Summary")
    questions_count = sum(1 for a in raw_activities if a.activity_type == "Chat Q&A")
    concepts_count = sum(1 for a in raw_activities if a.activity_type == "Key Concepts")
    enriched_activities = _enrich_activities_for_user(
        user.user_id, session_id, raw_activities, docs=docs
    )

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
        recent_activity=enriched_activities,
        documents=[d.model_dump(mode="json") for d in docs],
    )


@router.get("/activities", response_model=list[ActivityEntry])
def list_learning_activities(
    limit: int = Query(default=50, ge=1, le=100),
    user: UserPublic = Depends(require_authenticated_user),
) -> list[ActivityEntry]:
    """Return enriched clickable learning activities scoped strictly to the authenticated user."""
    session_id = _user_session_id(user)
    raw_activities = get_auth_store().list_activities(user.user_id, limit=limit)
    return _enrich_activities_for_user(user.user_id, session_id, raw_activities)


@router.get("/activities/{activity_id}", response_model=ActivityDetailResponse)
def get_learning_activity_detail(
    activity_id: str,
    user: UserPublic = Depends(require_authenticated_user),
) -> ActivityDetailResponse:
    """Reopen a previously completed learning activity strictly owned by the user without regenerating."""
    session_id = _user_session_id(user)
    raw_activities = get_auth_store().list_activities(user.user_id, limit=100)
    enriched_list = _enrich_activities_for_user(user.user_id, session_id, raw_activities)
    entry = next((item for item in enriched_list if item.activity_id == activity_id), None)
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Learning activity not found.",
        )

    if not entry.can_open:
        return ActivityDetailResponse(
            activity=entry,
            kind="unavailable",
            available=False,
            message=entry.unavailable_reason or "This activity is no longer available.",
        )

    session_store = get_session_store()

    if entry.activity_type in ("Quiz", "Quiz (In Progress)"):
        if not entry.resource_id:
            return ActivityDetailResponse(
                activity=entry,
                kind="unavailable",
                available=False,
                message="Original quiz record could not be located.",
            )
        quiz = get_quiz_store().get_quiz(user.user_id, entry.resource_id)
        if quiz is None:
            return ActivityDetailResponse(
                activity=entry,
                kind="unavailable",
                available=False,
                message="This quiz is no longer available (its document may have been deleted).",
            )
        if quiz.status == QuizStatus.SUBMITTED:
            return ActivityDetailResponse(
                activity=entry,
                kind="quiz_results",
                available=True,
                quiz_results=build_results_from_record(quiz),
            )
        return ActivityDetailResponse(
            activity=entry,
            kind="quiz_pending",
            available=True,
            quiz_public=_to_public_view(quiz),
        )

    doc = session_store.get_document(session_id, entry.document_id)
    if doc is None:
        return ActivityDetailResponse(
            activity=entry,
            kind="unavailable",
            available=False,
            message="The source PDF document for this activity has been deleted.",
        )

    if entry.activity_type == "PDF Summary":
        summary_type = entry.resource_id or _extract_summary_type(entry.detail)
        saved_summary = (
            session_store.get_cached_summary(doc, summary_type)
            if summary_type
            else None
        )
        if saved_summary is None and summary_type is None:
            rows = [
                r
                for r in session_store.list_summaries(session_id, doc.document_id)
                if r.get("summary_type") != "concepts" and str(r.get("content") or "").strip()
            ]
            if rows:
                saved_summary = session_store.get_cached_summary(doc, str(rows[0]["summary_type"]))
        if saved_summary is None:
            return ActivityDetailResponse(
                activity=entry,
                kind="unavailable",
                available=False,
                message="Saved summary content is no longer available for this document.",
                document=doc.model_dump(mode="json"),
            )
        return ActivityDetailResponse(
            activity=entry,
            kind="summary",
            available=True,
            document=doc.model_dump(mode="json"),
            summary=saved_summary,
        )

    if entry.activity_type == "Chat / Q&A":
        messages = session_store.get_chat_history(session_id, doc.document_id)
        return ActivityDetailResponse(
            activity=entry,
            kind="chat",
            available=True,
            document=doc.model_dump(mode="json"),
            chat_messages=messages,
            message=(
                None
                if messages
                else "No saved messages remain in this document's chat history."
            ),
        )

    if entry.activity_type == "Uploaded PDF":
        return ActivityDetailResponse(
            activity=entry,
            kind="document",
            available=True,
            document=doc.model_dump(mode="json"),
        )

    return ActivityDetailResponse(
        activity=entry,
        kind="unavailable",
        available=False,
        message=entry.unavailable_reason or "This activity cannot be reopened.",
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
    SupabasePDFStorage().upload_pdf_bytes(session_id, document_id, content)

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


@router.post("/documents/upload-url", response_model=DirectUploadInitResponse)
def dashboard_init_direct_upload(
    payload: DirectUploadInitRequest,
    user: UserPublic = Depends(require_authenticated_user),
) -> DirectUploadInitResponse:
    """Issue a presigned direct-to-storage upload URL for authenticated user PDFs."""
    return prepare_direct_upload(_user_session_id(user), payload)


@router.post(
    "/documents/process-storage",
    response_model=DocumentMetadata,
    status_code=status.HTTP_201_CREATED,
)
def dashboard_process_storage_upload(
    payload: DirectUploadCompleteRequest,
    background_tasks: BackgroundTasks,
    user: UserPublic = Depends(require_authenticated_user),
) -> DocumentMetadata:
    """Validate and index a user PDF uploaded directly to persistent Supabase Storage."""
    return complete_direct_upload(
        _user_session_id(user),
        payload,
        background_tasks,
        user_id=user.user_id,
    )


@router.get("/documents/{document_id}/status", response_model=DocumentMetadata)
def dashboard_document_status(
    document_id: str,
    user: UserPublic = Depends(require_authenticated_user),
) -> DocumentMetadata:
    return get_owned_document(_user_session_id(user), document_id)


@router.post("/documents/{document_id}/retry", response_model=DocumentMetadata)
def dashboard_retry_document(
    document_id: str,
    background_tasks: BackgroundTasks,
    process_async: bool = Query(default=True),
    user: UserPublic = Depends(require_authenticated_user),
) -> DocumentMetadata:
    """Safely retry indexing for a failed or stalled PDF under the user's partition."""
    session_id = _user_session_id(user)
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


@router.delete("/documents/{document_id}", response_model=DeleteDocumentResponse)
def dashboard_delete_document(
    document_id: str,
    user: UserPublic = Depends(require_authenticated_user),
) -> DeleteDocumentResponse:
    session_id = _user_session_id(user)
    doc = get_owned_document(session_id, document_id)
    removed_chunks = get_vector_store().delete_document_chunks(session_id, document_id)
    deleted = get_session_store().delete_document(session_id, document_id)
    SupabasePDFStorage().delete_pdf_object(session_id, document_id)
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
    except (LLMConfigurationError, LLMInvocationError) as exc:
        raise_http_for_llm_error(exc)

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
        activity_id=f"chat_{document.document_id[:8]}_{uuid4().hex[:8]}",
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
    store = get_session_store()

    if payload.batch_size is None:
        cached = store.get_cached_summary(document, payload.summary_type.value)
        if cached is not None:
            return cached

    try:
        res = get_summarizer_service().summarize(
            document=document,
            summary_type=payload.summary_type,
            batch_size=payload.batch_size,
        )
    except SummaryInProgressError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (LLMConfigurationError, LLMInvocationError) as exc:
        raise_http_for_llm_error(exc)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    store.save_summary_response(session_id, res)
    get_auth_store().record_activity(
        user_id=user.user_id,
        document_id=document.document_id,
        document_name=document.filename,
        activity_type="AI Summary",
        detail=f"{payload.summary_type.value} summary",
        activity_id=f"sum_{payload.summary_type.value}_{uuid4().hex[:8]}",
    )
    return res


@router.post("/concepts", response_model=ConceptsResponse)
def dashboard_concepts(
    payload: ConceptsRequest,
    user: UserPublic = Depends(require_authenticated_user),
) -> ConceptsResponse:
    session_id = _user_session_id(user)
    document = get_owned_document(session_id, payload.document_id, require_indexed=True)
    store = get_session_store()

    if payload.batch_size is None:
        cached = store.get_cached_concepts(document)
        if cached is not None:
            return cached

    try:
        res = get_summarizer_service().extract_concepts(
            document=document,
            batch_size=payload.batch_size,
        )
    except SummaryInProgressError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (LLMConfigurationError, LLMInvocationError) as exc:
        raise_http_for_llm_error(exc)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    store.save_concepts_response(session_id, res)
    get_auth_store().record_activity(
        user_id=user.user_id,
        document_id=document.document_id,
        document_name=document.filename,
        activity_type="Key Concepts",
        detail=f"{len(res.key_concepts)} concepts extracted",
    )
    return res
