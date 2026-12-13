"""Chat With Your PDF (RAG Q&A) API routes."""

from fastapi import APIRouter, Depends, HTTPException, status

from backend.dependencies import get_owned_document, require_session_id
from backend.models.schemas import (
    ChatHistoryResponse,
    ChatMessage,
    ChatRequest,
    ChatResponse,
)
from backend.services.llm_client import LLMConfigurationError, LLMInvocationError
from backend.services.rag_pipeline import get_rag_pipeline
from backend.services.session_store import get_session_store

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
def chat_with_pdf(
    payload: ChatRequest,
    session_id: str = Depends(require_session_id),
) -> ChatResponse:
    """Answer a question strictly from the uploaded document in the current session."""
    document = get_owned_document(session_id, payload.document_id, require_indexed=True)
    store = get_session_store()
    history = store.get_chat_history(session_id, payload.document_id)

    pipeline = get_rag_pipeline()
    try:
        response = pipeline.answer_question(
            document=document,
            question=payload.question,
            history=history,
            top_k=payload.top_k,
            include_history=payload.include_history,
        )
    except LLMConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except LLMInvocationError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    store.append_chat_messages(
        session_id,
        payload.document_id,
        [
            ChatMessage(role="user", content=payload.question.strip()),
            ChatMessage(
                role="assistant",
                content=response.answer,
                sources=response.sources,
            ),
        ],
    )
    return response


@router.get("/{document_id}/history", response_model=ChatHistoryResponse)
def get_chat_history(
    document_id: str,
    session_id: str = Depends(require_session_id),
) -> ChatHistoryResponse:
    """Return session-scoped chat history for a document."""
    get_owned_document(session_id, document_id)
    store = get_session_store()
    return ChatHistoryResponse(
        session_id=session_id,
        document_id=document_id,
        messages=store.get_chat_history(session_id, document_id),
    )


@router.delete("/{document_id}/history", response_model=ChatHistoryResponse)
def clear_chat_history(
    document_id: str,
    session_id: str = Depends(require_session_id),
) -> ChatHistoryResponse:
    """Clear session-scoped chat history for a document."""
    get_owned_document(session_id, document_id)
    store = get_session_store()
    store.clear_chat_history(session_id, document_id)
    return ChatHistoryResponse(
        session_id=session_id,
        document_id=document_id,
        messages=[],
    )
