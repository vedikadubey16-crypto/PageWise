"""Public landing page, auth screens, protected dashboard shell, and legal static routes."""

from fastapi import APIRouter, Cookie, Depends, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from backend.config import PROJECT_ROOT, get_settings
from backend.dependencies import SESSION_COOKIE_NAME, get_optional_authenticated_user
from backend.models.auth_schemas import UserPublic

LANDING_DIR = PROJECT_ROOT / "landing"
APP_UI_DIR = PROJECT_ROOT / "app_ui"

router = APIRouter(tags=["landing"])

_NO_STORE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate",
    "Pragma": "no-cache",
}


def _clear_stale_session_cookie(response: FileResponse | RedirectResponse, request: Request) -> None:
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    is_https = request.url.scheme == "https" or forwarded_proto == "https"
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=is_https,
    )


@router.get("/", include_in_schema=False)
def serve_landing_page():
    """Serve the PageWise main public landing page."""
    return FileResponse(LANDING_DIR / "index.html", media_type="text/html")


@router.get("/privacy", include_in_schema=False)
def serve_privacy_page():
    """Serve the PageWise Privacy Policy page."""
    return FileResponse(LANDING_DIR / "privacy.html", media_type="text/html")


@router.get("/terms", include_in_schema=False)
def serve_terms_page():
    """Serve the PageWise Terms of Service page."""
    return FileResponse(LANDING_DIR / "terms.html", media_type="text/html")


@router.get("/login", include_in_schema=False)
def serve_login_page(
    request: Request,
    pagewise_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    user: UserPublic | None = Depends(get_optional_authenticated_user),
):
    """Serve the PageWise Login / Sign Up screen (redirect to /dashboard only for valid active sessions)."""
    if user is not None:
        return RedirectResponse(url="/dashboard", status_code=303, headers=_NO_STORE_HEADERS)
    resp = FileResponse(APP_UI_DIR / "login.html", media_type="text/html", headers=_NO_STORE_HEADERS)
    if pagewise_session:
        _clear_stale_session_cookie(resp, request)
    return resp


@router.get("/verify-otp", include_in_schema=False)
def serve_verify_otp_page():
    """Serve the PageWise Email OTP Verification screen."""
    return FileResponse(APP_UI_DIR / "verify-otp.html", media_type="text/html", headers=_NO_STORE_HEADERS)


@router.get("/dashboard", include_in_schema=False)
def serve_dashboard_page(
    request: Request,
    pagewise_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    user: UserPublic | None = Depends(get_optional_authenticated_user),
):
    """Serve the protected PageWise Application Dashboard; redirect unauthenticated visitors."""
    if user is None:
        resp = RedirectResponse(url="/login", status_code=303, headers=_NO_STORE_HEADERS)
        if pagewise_session:
            _clear_stale_session_cookie(resp, request)
        return resp
    return FileResponse(APP_UI_DIR / "dashboard.html", media_type="text/html", headers=_NO_STORE_HEADERS)


@router.get("/api/public-config")
def get_public_config() -> JSONResponse:
    """Expose non-sensitive workspace URL for landing page CTA routing."""
    settings = get_settings()
    return JSONResponse(
        {
            "app_url": settings.app_url,
            "app_name": "PageWise",
        }
    )
