"""Health and safe runtime configuration endpoint."""

from fastapi import APIRouter

from backend.config import get_settings
from backend.models.schemas import HealthResponse

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Return service health and non-sensitive model/RAG settings."""
    settings = get_settings()
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=settings.app_version,
        groq_configured=settings.is_groq_configured,
        groq_model=settings.groq_model,
        embedding_model=settings.embedding_model,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        retrieval_top_k=settings.retrieval_top_k,
        summary_batch_size=settings.summary_batch_size,
    )
