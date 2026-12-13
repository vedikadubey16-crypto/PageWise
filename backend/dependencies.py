"""FastAPI request dependencies for session validation, auth tokens, and document ownership."""

from typing import Optional

from fastapi import Cookie, Header, HTTPException, status

from backend.models.auth_schemas import UserPublic
from backend.models.schemas import DocumentMetadata, DocumentStatus
from backend.services.auth_store import get_auth_store
from backend.services.session_store import get_session_store
from backend.utils.text_utils import validate_session_id

SESSION_COOKIE_NAME = "pagewise_session"


def require_session_id(
    x_session_id: str = Header(..., alias="X-Session-ID"),
) -> str:
    """Extract and validate X-Session-ID header."""
    try:
        return validate_session_id(x_session_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


def get_owned_document(
    session_id: str,
    document_id: str,
    require_indexed: bool = False,
) -> DocumentMetadata:
    """Fetch a document only if it belongs to the caller's session."""
    store = get_session_store()
    doc = store.get_document(session_id, document_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found in the current session.",
        )
    if require_indexed and doc.status != DocumentStatus.INDEXED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Document is not ready for RAG operations (current status: {doc.status.value}).",
        )
    return doc


def _extract_token(
    cookie_token: Optional[str],
    authorization: Optional[str],
) -> Optional[str]:
    if cookie_token:
        return cookie_token
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def get_optional_authenticated_user(
    pagewise_session: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    authorization: Optional[str] = Header(default=None),
) -> Optional[UserPublic]:
    """Return authenticated user if valid session cookie/bearer token is present."""
    token = _extract_token(pagewise_session, authorization)
    if not token:
        return None
    return get_auth_store().verify_session_token(token)


def require_authenticated_user(
    pagewise_session: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    authorization: Optional[str] = Header(default=None),
) -> UserPublic:
    """Enforce authentication for protected dashboard and user API routes."""
    token = _extract_token(pagewise_session, authorization)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )
    user = get_auth_store().verify_session_token(token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session has expired or is invalid. Please sign in again.",
        )
    return user
