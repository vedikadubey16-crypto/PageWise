"""Authentication, registration, OTP verification, and password reset API routes."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from backend.config import get_settings
from backend.dependencies import SESSION_COOKIE_NAME, require_authenticated_user
from backend.models.auth_schemas import (
    AuthResponse,
    ForgotPasswordRequest,
    LoginRequest,
    OTPVerifyRequest,
    RegisterRequest,
    ResendOTPRequest,
    ResetPasswordRequest,
    UserPublic,
)
from backend.services.auth_store import AuthError, get_auth_store
from backend.services.email_service import EmailDeliveryError, send_otp_email

router = APIRouter(prefix="/api/auth", tags=["authentication"])


def _is_https_request(request: Request) -> bool:
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or forwarded_proto == "https"


def _cookie_policy(request: Request) -> tuple[bool, str]:
    is_https = _is_https_request(request)
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    host = (request.headers.get("host") or "").strip()
    is_cross_origin = bool(origin and host and not origin.endswith(f"://{host}"))
    if is_https and is_cross_origin:
        return True, "none"
    return is_https, "lax"


def _set_auth_cookie(
    response: Response, request: Request, token: str, max_age: int
) -> None:
    secure, samesite = _cookie_policy(request)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        samesite=samesite,
        secure=secure,
        path="/",
    )


def _raise_http_auth_error(exc: AuthError) -> None:
    headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after > 0 else None
    raise HTTPException(
        status_code=exc.status_code,
        detail=exc.message,
        headers=headers,
    ) from exc


@router.get("/providers")
def auth_providers() -> dict:
    """Report which optional external auth providers are genuinely configured."""
    settings = get_settings()
    return {
        "google_enabled": bool((settings.google_client_id or "").strip()),
        "otp_resend_cooldown_seconds": settings.otp_resend_cooldown_seconds,
    }


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest) -> AuthResponse:
    """Create an unverified account, hash password with scrypt, and send email OTP."""
    store = get_auth_store()
    settings = get_settings()
    try:
        user, otp_code = store.register_user(
            full_name=payload.full_name,
            email=payload.email,
            password=payload.password,
            confirm_password=payload.confirm_password,
        )
    except AuthError as exc:
        _raise_http_auth_error(exc)

    try:
        send_otp_email(user.email, otp_code, purpose="register")
    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    return AuthResponse(
        authenticated=False,
        requires_otp=True,
        email=user.email,
        message="Account created. Enter the 6-digit verification code sent to your email.",
        resend_cooldown_seconds=settings.otp_resend_cooldown_seconds,
    )


@router.post("/verify-otp", response_model=AuthResponse)
def verify_otp(
    payload: OTPVerifyRequest,
    request: Request,
    response: Response,
) -> AuthResponse:
    """Verify 6-digit email OTP and establish an authenticated HttpOnly session."""
    store = get_auth_store()
    try:
        user = store.verify_registration_otp(email=payload.email, otp_code=payload.otp)
    except AuthError as exc:
        _raise_http_auth_error(exc)

    token, ttl_seconds = store.create_session_token(
        user_id=user.user_id, remember_me=payload.remember_me
    )
    _set_auth_cookie(response, request, token, ttl_seconds)
    return AuthResponse(
        authenticated=True,
        requires_otp=False,
        email=user.email,
        message="Email verified successfully. Redirecting to dashboard...",
        user=user,
        access_token=token,
    )


@router.post("/resend-otp")
def resend_otp(payload: ResendOTPRequest) -> dict:
    """Issue a new 6-digit OTP subject to resend cooldown and hourly rate limits."""
    store = get_auth_store()
    settings = get_settings()
    try:
        otp_code = store.issue_resend_otp(email=payload.email, purpose=payload.purpose)
    except AuthError as exc:
        _raise_http_auth_error(exc)

    try:
        send_otp_email(payload.email.strip().lower(), otp_code, purpose=payload.purpose)
    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    return {
        "sent": True,
        "message": "A new verification code has been sent to your email.",
        "resend_cooldown_seconds": settings.otp_resend_cooldown_seconds,
    }


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
) -> AuthResponse:
    """Authenticate credentials; require OTP verification if email is not yet verified."""
    store = get_auth_store()
    settings = get_settings()
    try:
        user, pending_otp = store.authenticate_user(
            email=payload.email, password=payload.password
        )
    except AuthError as exc:
        _raise_http_auth_error(exc)

    if pending_otp is not None:
        clean_email = payload.email.strip().lower()
        try:
            send_otp_email(clean_email, pending_otp, purpose="register")
        except EmailDeliveryError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            ) from exc
        return AuthResponse(
            authenticated=False,
            requires_otp=True,
            email=clean_email,
            message="Email verification required. A 6-digit code was sent to your email.",
            resend_cooldown_seconds=settings.otp_resend_cooldown_seconds,
        )

    assert user is not None
    token, ttl_seconds = store.create_session_token(
        user_id=user.user_id, remember_me=payload.remember_me
    )
    _set_auth_cookie(response, request, token, ttl_seconds)
    return AuthResponse(
        authenticated=True,
        requires_otp=False,
        email=user.email,
        message="Signed in successfully.",
        user=user,
        access_token=token,
    )


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest) -> dict:
    """Send password reset OTP if account exists (always returns uniform safe message)."""
    store = get_auth_store()
    try:
        otp_code = store.request_password_reset(payload.email)
    except AuthError as exc:
        _raise_http_auth_error(exc)

    if otp_code:
        try:
            send_otp_email(payload.email.strip().lower(), otp_code, purpose="reset")
        except EmailDeliveryError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            ) from exc

    return {
        "sent": True,
        "message": "If an account exists for that email, a 6-digit reset code has been sent.",
    }


@router.post("/reset-password", response_model=AuthResponse)
def reset_password(payload: ResetPasswordRequest) -> AuthResponse:
    """Verify reset OTP and update password hash securely."""
    store = get_auth_store()
    try:
        user = store.reset_password_with_otp(
            email=payload.email,
            otp_code=payload.otp,
            new_password=payload.new_password,
            confirm_password=payload.confirm_password,
        )
    except AuthError as exc:
        _raise_http_auth_error(exc)

    return AuthResponse(
        authenticated=False,
        requires_otp=False,
        email=user.email,
        message="Password updated successfully. You can now sign in.",
    )


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    """Clear the authenticated session cookie."""
    secure, samesite = _cookie_policy(request)
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite=samesite,
        secure=secure,
    )
    return {"logged_out": True}


@router.get("/me", response_model=UserPublic)
def get_current_user(user: UserPublic = Depends(require_authenticated_user)) -> UserPublic:
    """Return the authenticated user's profile or 401 if unauthenticated."""
    return user
