"""Public landing page, auth screens, protected dashboard shell, and legal static routes."""

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from backend.config import PROJECT_ROOT, get_settings
from backend.dependencies import get_optional_authenticated_user
from backend.models.auth_schemas import UserPublic

LANDING_DIR = PROJECT_ROOT / "landing"
APP_UI_DIR = PROJECT_ROOT / "app_ui"

router = APIRouter(tags=["landing"])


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
    user: UserPublic | None = Depends(get_optional_authenticated_user),
):
    """Serve the PageWise Login / Sign Up screen (redirect to /dashboard if already signed in)."""
    if user is not None:
        return RedirectResponse(url="/dashboard", status_code=303)
    return FileResponse(APP_UI_DIR / "login.html", media_type="text/html")


@router.get("/verify-otp", include_in_schema=False)
def serve_verify_otp_page():
    """Serve the PageWise Email OTP Verification screen."""
    return FileResponse(APP_UI_DIR / "verify-otp.html", media_type="text/html")


@router.get("/dashboard", include_in_schema=False)
def serve_dashboard_page(
    user: UserPublic | None = Depends(get_optional_authenticated_user),
):
    """Serve the protected PageWise Application Dashboard; redirect unauthenticated visitors."""
    if user is None:
        return RedirectResponse(url="/login", status_code=303)
    return FileResponse(APP_UI_DIR / "dashboard.html", media_type="text/html")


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
