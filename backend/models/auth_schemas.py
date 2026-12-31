"""Authentication, OTP, and dashboard activity Pydantic schemas."""

from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field

from backend.models.quiz_schemas import QuizPublicResponse, QuizResultsResponse
from backend.models.schemas import ChatMessage, SummaryResponse


class UserPublic(BaseModel):
    """Safe user profile exposed to the frontend (never includes password hashes)."""

    user_id: str
    full_name: str
    email: str
    is_verified: bool
    created_at: datetime
    last_login_at: Optional[datetime] = None


class RegisterRequest(BaseModel):
    """User registration payload."""

    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    """User sign-in payload."""

    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)
    remember_me: bool = False


class OTPVerifyRequest(BaseModel):
    """6-digit OTP verification payload."""

    email: str = Field(..., min_length=5, max_length=254)
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")
    remember_me: bool = False


class ResendOTPRequest(BaseModel):
    """Request to resend an email verification OTP."""

    email: str = Field(..., min_length=5, max_length=254)
    purpose: str = Field(default="register", pattern=r"^(register|reset)$")


class ForgotPasswordRequest(BaseModel):
    """Request password reset OTP."""

    email: str = Field(..., min_length=5, max_length=254)


class ResetPasswordRequest(BaseModel):
    """Complete password reset using email OTP."""

    email: str = Field(..., min_length=5, max_length=254)
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")
    new_password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)


class AuthResponse(BaseModel):
    """Authentication status returned by login, register, and OTP endpoints."""

    authenticated: bool
    requires_otp: bool = False
    email: Optional[str] = None
    message: str
    user: Optional[UserPublic] = None
    resend_cooldown_seconds: int = 0
    access_token: Optional[str] = None


class ActivityEntry(BaseModel):
    """Real persisted learning activity item for a verified user."""

    activity_id: str
    document_id: str
    document_name: str
    activity_type: str
    detail: str = ""
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    title: str = ""
    resource_id: Optional[str] = None
    score_display: Optional[str] = None
    can_open: bool = True
    unavailable_reason: Optional[str] = None


class ActivityDetailResponse(BaseModel):
    """Full preserved payload for reopening a historical learning activity."""

    activity: ActivityEntry
    kind: str
    available: bool = True
    message: Optional[str] = None
    document: Optional[dict[str, Any]] = None
    summary: Optional[SummaryResponse] = None
    chat_messages: list[ChatMessage] = Field(default_factory=list)
    quiz_results: Optional[QuizResultsResponse] = None
    quiz_public: Optional[QuizPublicResponse] = None


class DashboardStats(BaseModel):
    """Real computed learning metrics (zero invented placeholders)."""

    documents_count: int = 0
    indexed_documents: int = 0
    total_pages: int = 0
    total_chunks: int = 0
    summaries_generated: int = 0
    questions_asked: int = 0
    concepts_extracted: int = 0


class DashboardOverviewResponse(BaseModel):
    """Authenticated user dashboard payload."""

    user: UserPublic
    session_id: str
    stats: DashboardStats
    recent_activity: list[ActivityEntry]
    documents: list[dict]
