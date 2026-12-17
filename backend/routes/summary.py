"""RAG-based summarization and key concept extraction routes."""

from fastapi import APIRouter, Depends, HTTPException, status

from backend.dependencies import get_owned_document, require_session_id
from backend.models.schemas import (
    ConceptsRequest,
    ConceptsResponse,
    SummaryRequest,
    SummaryResponse,
)
from backend.services.llm_client import (
    LLMConfigurationError,
    LLMInvocationError,
    raise_http_for_llm_error,
)
from backend.services.session_store import get_session_store
from backend.services.summarizer import SummaryInProgressError, get_summarizer_service

router = APIRouter(prefix="/api", tags=["summarization"])


@router.post("/summary", response_model=SummaryResponse)
def generate_summary(
    payload: SummaryRequest,
    session_id: str = Depends(require_session_id),
) -> SummaryResponse:
    """Generate a RAG-based map-reduce summary for an indexed document (reusing stored summary if present)."""
    document = get_owned_document(session_id, payload.document_id, require_indexed=True)
    store = get_session_store()

    if payload.batch_size is None:
        cached = store.get_cached_summary(document, payload.summary_type.value)
        if cached is not None:
            return cached

    summarizer = get_summarizer_service()
    try:
        res = summarizer.summarize(
            document=document,
            summary_type=payload.summary_type,
            batch_size=payload.batch_size,
        )
    except SummaryInProgressError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (LLMConfigurationError, LLMInvocationError) as exc:
        raise_http_for_llm_error(exc)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    store.save_summary_response(session_id, res)
    return res


@router.post("/concepts", response_model=ConceptsResponse)
def extract_concepts(
    payload: ConceptsRequest,
    session_id: str = Depends(require_session_id),
) -> ConceptsResponse:
    """Extract important topics, concepts, definitions, terminology, and takeaways."""
    document = get_owned_document(session_id, payload.document_id, require_indexed=True)
    store = get_session_store()

    if payload.batch_size is None:
        cached = store.get_cached_concepts(document)
        if cached is not None:
            return cached

    summarizer = get_summarizer_service()
    try:
        res = summarizer.extract_concepts(
            document=document,
            batch_size=payload.batch_size,
        )
    except SummaryInProgressError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except (LLMConfigurationError, LLMInvocationError) as exc:
        raise_http_for_llm_error(exc)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    store.save_concepts_response(session_id, res)
    return res
