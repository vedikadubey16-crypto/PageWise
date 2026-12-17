"""Health and safe runtime configuration endpoints."""

from typing import Any, Optional

from fastapi import APIRouter, Depends

from backend.config import get_settings
from backend.database.supabase_client import (
    check_supabase_connection,
    get_optional_supabase_client,
    is_supabase_ready,
)
from backend.models.schemas import HealthResponse

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Return service health and non-sensitive model/RAG/database settings."""
    settings = get_settings()
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=settings.app_version,
        llm_provider=settings.active_llm_provider,
        groq_configured=settings.is_groq_configured,
        groq_model=settings.groq_model,
        embedding_model=settings.embedding_model,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        retrieval_top_k=settings.retrieval_top_k,
        summary_batch_size=settings.summary_batch_size,
        supabase_configured=settings.is_supabase_configured,
        supabase_schema_ready=is_supabase_ready(),
    )


@router.get("/health/supabase")
def supabase_health_check(
    client: Optional[Any] = Depends(get_optional_supabase_client),
) -> dict:
    """Return safe, credential-free Supabase connectivity, RLS, and schema readiness status."""
    status_obj = check_supabase_connection(client=client)
    return {
        "configured": status_obj.configured,
        "connected": status_obj.connected,
        "schema_ready": status_obj.schema_ready,
        "service_role_configured": status_obj.service_role_configured,
        "rls_blocked": status_obj.rls_blocked,
        "missing_tables": list(status_obj.missing_tables),
        "error": status_obj.error,
    }
