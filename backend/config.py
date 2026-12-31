"""Application configuration loaded from environment variables."""

from functools import lru_cache
import os
from pathlib import Path
import tempfile
from typing import Any

from dotenv import load_dotenv
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def resolve_project_path(*parts: str) -> Path:
    """Resolve a repository-relative path reliably across local and Vercel runtimes."""
    candidates: list[Path] = [PROJECT_ROOT]
    vercel_task_root = Path("/var/task")
    if vercel_task_root not in candidates:
        candidates.append(vercel_task_root)
    try:
        cwd = Path.cwd().resolve()
        if cwd not in candidates:
            candidates.append(cwd)
    except OSError:
        pass

    for root in candidates:
        candidate = root.joinpath(*parts)
        if candidate.exists():
            return candidate
    return PROJECT_ROOT.joinpath(*parts)

_AUTH_SECRET_PLACEHOLDERS = {
    "",
    "your_auth_secret_key",
    "replace_with_a_long_random_secret_in_production",
}

_NUMERIC_ENV_KEYS = (
    "llm_temperature",
    "LLM_TEMPERATURE",
    "llm_request_timeout_seconds",
    "LLM_REQUEST_TIMEOUT_SECONDS",
    "llm_max_retries",
    "LLM_MAX_RETRIES",
    "llm_retry_base_delay_seconds",
    "LLM_RETRY_BASE_DELAY_SECONDS",
    "chunk_size",
    "CHUNK_SIZE",
    "chunk_overlap",
    "CHUNK_OVERLAP",
    "retrieval_top_k",
    "RETRIEVAL_TOP_K",
    "summary_batch_size",
    "SUMMARY_BATCH_SIZE",
    "summary_max_batch_chars",
    "SUMMARY_MAX_BATCH_CHARS",
    "max_upload_size_mb",
    "MAX_UPLOAD_SIZE_MB",
    "backend_port",
    "BACKEND_PORT",
    "otp_expiry_minutes",
    "OTP_EXPIRY_MINUTES",
    "otp_resend_cooldown_seconds",
    "OTP_RESEND_COOLDOWN_SECONDS",
    "smtp_port",
    "SMTP_PORT",
)


class Settings(BaseSettings):
    """Central configuration for PageWise backend services."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="before")
    @classmethod
    def _strip_blank_numeric_fields(cls, values: Any) -> Any:
        if not isinstance(values, dict):
            return values
        cleaned = dict(values)
        for key in _NUMERIC_ENV_KEYS:
            if key in cleaned and isinstance(cleaned[key], str) and not cleaned[key].strip():
                cleaned.pop(key)
        return cleaned

    app_name: str = "PageWise API"
    app_version: str = "1.0.0"
    app_env: str = Field(default="development", validation_alias="APP_ENV")

    # LLM configuration (Groq)
    llm_provider: str = Field(default="groq", validation_alias="LLM_PROVIDER")
    groq_api_key: str = Field(default="", validation_alias="GROQ_API_KEY")
    groq_model: str = Field(default="openai/gpt-oss-120b", validation_alias="GROQ_MODEL")
    llm_temperature: float = Field(default=0.2, validation_alias="LLM_TEMPERATURE")
    llm_request_timeout_seconds: float = Field(
        default=90.0, ge=5.0, le=300.0, validation_alias="LLM_REQUEST_TIMEOUT_SECONDS"
    )
    llm_max_retries: int = Field(
        default=3, ge=0, le=6, validation_alias="LLM_MAX_RETRIES"
    )
    llm_retry_base_delay_seconds: float = Field(
        default=1.5, ge=0.0, le=30.0, validation_alias="LLM_RETRY_BASE_DELAY_SECONDS"
    )

    # Embedding & Vector DB configuration (local SentenceTransformer + ChromaDB)
    embedding_model: str = Field(default="all-MiniLM-L6-v2", validation_alias="EMBEDDING_MODEL")
    chroma_persist_dir: str = Field(default="chroma_db", validation_alias="CHROMA_PERSIST_DIR")
    chroma_collection_name: str = Field(
        default="pagewise_documents", validation_alias="CHROMA_COLLECTION_NAME"
    )
    chroma_host: str = Field(default="", validation_alias="CHROMA_HOST")
    chroma_port: int = Field(default=8000, validation_alias="CHROMA_PORT")
    chroma_ssl: bool = Field(default=False, validation_alias="CHROMA_SSL")
    chroma_api_key: str = Field(default="", validation_alias="CHROMA_API_KEY")
    chroma_tenant: str = Field(default="", validation_alias="CHROMA_TENANT")
    chroma_database: str = Field(default="", validation_alias="CHROMA_DATABASE")

    # Chunking, Retrieval & Summarization parameters
    chunk_size: int = Field(default=1000, validation_alias="CHUNK_SIZE")
    chunk_overlap: int = Field(default=200, validation_alias="CHUNK_OVERLAP")
    retrieval_top_k: int = Field(default=5, validation_alias="RETRIEVAL_TOP_K")
    summary_batch_size: int = Field(default=6, validation_alias="SUMMARY_BATCH_SIZE")
    summary_max_batch_chars: int = Field(
        default=4500, ge=1000, le=20000, validation_alias="SUMMARY_MAX_BATCH_CHARS"
    )
    max_upload_size_mb: int = Field(default=50, validation_alias="MAX_UPLOAD_SIZE_MB")

    # Server & storage
    backend_host: str = Field(default="127.0.0.1", validation_alias="BACKEND_HOST")
    backend_port: int = Field(default=8000, validation_alias="BACKEND_PORT")
    backend_api_url: str = Field(default="", validation_alias="BACKEND_API_URL")
    frontend_url: str = Field(default="", validation_alias="FRONTEND_URL")
    cors_origins: str = Field(default="", validation_alias="CORS_ORIGINS")
    app_url: str = Field(default="/login", validation_alias="APP_URL")
    data_dir: str = Field(default="data", validation_alias="DATA_DIR")
    # Supabase configuration
    supabase_url: str = Field(default="", validation_alias="SUPABASE_URL")
    supabase_key: str = Field(default="", validation_alias="SUPABASE_KEY")
    supabase_service_role_key: str = Field(
        default="", validation_alias="SUPABASE_SERVICE_ROLE_KEY"
    )
    supabase_storage_bucket: str = Field(
        default="pagewise-pdfs", validation_alias="SUPABASE_STORAGE_BUCKET"
    )

    # Authentication & OTP configuration
    auth_secret_key: str = Field(default="", validation_alias="AUTH_SECRET_KEY")
    otp_expiry_minutes: int = Field(default=10, validation_alias="OTP_EXPIRY_MINUTES")
    otp_resend_cooldown_seconds: int = Field(
        default=60, validation_alias="OTP_RESEND_COOLDOWN_SECONDS"
    )
    resend_api_key: str = Field(default="", validation_alias="RESEND_API_KEY")
    resend_from_email: str = Field(default="", validation_alias="RESEND_FROM_EMAIL")
    resend_from_name: str = Field(default="PageWise", validation_alias="RESEND_FROM_NAME")
    smtp_host: str = Field(default="", validation_alias="SMTP_HOST")
    smtp_port: int = Field(default=587, validation_alias="SMTP_PORT")
    smtp_user: str = Field(default="", validation_alias="SMTP_USER")
    smtp_password: str = Field(default="", validation_alias="SMTP_PASSWORD")
    smtp_from: str = Field(default="", validation_alias="SMTP_FROM")
    smtp_from_email: str = Field(default="", validation_alias="SMTP_FROM_EMAIL")
    smtp_from_name: str = Field(default="PageWise", validation_alias="SMTP_FROM_NAME")
    google_client_id: str = Field(default="", validation_alias="GOOGLE_CLIENT_ID")

    @property
    def is_vercel(self) -> bool:
        return bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))

    @property
    def is_render(self) -> bool:
        return bool(os.environ.get("RENDER") or os.environ.get("RENDER_SERVICE_ID"))

    @property
    def is_auth_secret_configured(self) -> bool:
        return (self.auth_secret_key or "").strip() not in _AUTH_SECRET_PLACEHOLDERS

    @property
    def resolved_data_dir(self) -> Path:
        path = Path(self.data_dir)
        if path.is_absolute():
            return path
        if self.is_vercel:
            return Path(tempfile.gettempdir()) / "pagewise" / path
        return PROJECT_ROOT / path

    @property
    def resolved_chroma_dir(self) -> Path:
        path = Path(self.chroma_persist_dir)
        if path.is_absolute():
            return path
        if self.is_vercel:
            return Path(tempfile.gettempdir()) / "pagewise" / path
        return PROJECT_ROOT / path

    @property
    def active_llm_provider(self) -> str:
        return (self.llm_provider or "groq").strip().lower()

    @property
    def is_groq_configured(self) -> bool:
        if self.active_llm_provider != "groq":
            return False
        key = (self.groq_api_key or "").strip()
        if not key:
            return False
        return key.lower() not in {
            "your_groq_api_key_here",
            "your_api_key_here",
        }

    @property
    def is_production(self) -> bool:
        return (self.app_env or "").strip().lower() in {"prod", "production"}

    @property
    def is_resend_configured(self) -> bool:
        key = (self.resend_api_key or "").strip()
        return bool(key and not key.lower().startswith("your_resend_"))

    @property
    def effective_resend_from_email(self) -> str:
        explicit = (self.resend_from_email or "").strip()
        if explicit:
            return explicit
        fallback = (self.smtp_from_email or "").strip() or (self.smtp_from or "").strip()
        if fallback and "@" in fallback:
            domain = fallback.rsplit("@", 1)[-1].rstrip(">").strip().lower()
            if domain not in {"gmail.com", "googlemail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com"}:
                return fallback
        return "onboarding@resend.dev"

    @property
    def effective_smtp_from_email(self) -> str:
        return (
            self.smtp_from_email.strip()
            or self.smtp_from.strip()
            or self.smtp_user.strip()
        )

    @property
    def is_smtp_configured(self) -> bool:
        return bool(
            self.smtp_host.strip()
            and self.smtp_user.strip()
            and self.smtp_password.strip()
        )
    @property
    def normalized_backend_api_url(self) -> str:
        raw = (self.backend_api_url or "").strip()
        if not raw:
            return ""
        if not raw.lower().startswith(("http://", "https://")):
            is_local = raw.lower().startswith(("localhost", "127.0.0.1"))
            raw = f"{'http' if is_local else 'https'}://{raw}"
        raw = raw.rstrip("/")
        for suffix in ("/api/auth", "/api"):
            if raw.lower().endswith(suffix):
                raw = raw[: -len(suffix)].rstrip("/")
        return raw

    @property
    def parsed_cors_origins(self) -> list[str]:
        origins: list[str] = []
        raw_parts = [p.strip().rstrip("/") for p in (self.cors_origins or "").split(",")]
        for item in raw_parts:
            if item and item not in origins:
                origins.append(item)
        frontend = (self.frontend_url or "").strip().rstrip("/")
        if frontend and frontend not in origins and "*" not in origins:
            origins.append(frontend)
        return origins or ["*"]

    @property
    def is_supabase_configured(self) -> bool:
        return bool(
            self.supabase_url.strip()
            and self.supabase_key.strip()
        )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
