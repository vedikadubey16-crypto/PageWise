"""Application configuration loaded from environment variables."""

from functools import lru_cache
import os
from pathlib import Path
import tempfile

from dotenv import load_dotenv
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


class Settings(BaseSettings):
    """Central configuration for PageWise backend services."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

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

    # Embedding & Vector DB configuration (external HTTP embedding API via httpx)
    embedding_provider: str = Field(default="huggingface", validation_alias="EMBEDDING_PROVIDER")
    embedding_model: str = Field(default="all-MiniLM-L6-v2", validation_alias="EMBEDDING_MODEL")
    embedding_api_url: str = Field(default="", validation_alias="EMBEDDING_API_URL")
    embedding_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("EMBEDDING_API_KEY", "HF_TOKEN", "HUGGINGFACE_API_KEY"),
    )
    embedding_timeout_seconds: float = Field(
        default=30.0, ge=5.0, le=120.0, validation_alias="EMBEDDING_TIMEOUT_SECONDS"
    )
    embedding_batch_size: int = Field(
        default=32, ge=1, le=128, validation_alias="EMBEDDING_BATCH_SIZE"
    )
    embedding_max_retries: int = Field(
        default=3, ge=0, le=6, validation_alias="EMBEDDING_MAX_RETRIES"
    )
    chroma_persist_dir: str = Field(default="chroma_db", validation_alias="CHROMA_PERSIST_DIR")
    chroma_collection_name: str = Field(
        default="pagewise_documents", validation_alias="CHROMA_COLLECTION_NAME"
    )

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
    app_url: str = Field(default="/login", validation_alias="APP_URL")
    data_dir: str = Field(default="data", validation_alias="DATA_DIR")
    # Supabase configuration
    supabase_url: str = Field(default="", validation_alias="SUPABASE_URL")
    supabase_key: str = Field(default="", validation_alias="SUPABASE_KEY")
    supabase_service_role_key: str = Field(
        default="", validation_alias="SUPABASE_SERVICE_ROLE_KEY"
    )

    # Authentication & OTP configuration
    auth_secret_key: str = Field(default="", validation_alias="AUTH_SECRET_KEY")
    otp_expiry_minutes: int = Field(default=10, validation_alias="OTP_EXPIRY_MINUTES")
    otp_resend_cooldown_seconds: int = Field(
        default=60, validation_alias="OTP_RESEND_COOLDOWN_SECONDS"
    )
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
    def active_embedding_provider(self) -> str:
        return (self.embedding_provider or "huggingface").strip().lower()

    @property
    def resolved_embedding_api_url(self) -> str:
        explicit = (self.embedding_api_url or "").strip()
        if explicit:
            return explicit
        if self.active_embedding_provider in {"openai", "openai_compatible", "openai-compatible"}:
            return "https://api.openai.com/v1/embeddings"
        model_id = (self.embedding_model or "all-MiniLM-L6-v2").strip()
        if "/" not in model_id:
            model_id = f"sentence-transformers/{model_id}"
        return f"https://router.huggingface.co/hf-inference/models/{model_id}/pipeline/feature-extraction"

    @property
    def is_embedding_configured(self) -> bool:
        key = (self.embedding_api_key or "").strip()
        if not key:
            return False
        return key.lower() not in {
            "your_embedding_api_key_here",
            "your_hf_token_here",
            "your_huggingface_api_key_here",
            "your_api_key_here",
        }

    @property
    def is_production(self) -> bool:
        return (self.app_env or "").strip().lower() in {"prod", "production"}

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
    def is_supabase_configured(self) -> bool:
        return bool(
            self.supabase_url.strip()
            and self.supabase_key.strip()
        )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
