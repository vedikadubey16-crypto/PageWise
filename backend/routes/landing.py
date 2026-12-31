"""Public landing page, auth screens, protected dashboard shell, and legal static routes."""

import json
import logging
from pathlib import Path

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from backend.config import PROJECT_ROOT, get_settings, resolve_project_path
from backend.dependencies import SESSION_COOKIE_NAME, get_optional_authenticated_user
from backend.models.auth_schemas import UserPublic

logger = logging.getLogger("pagewise.landing")

LANDING_DIR = resolve_project_path("landing")
APP_UI_DIR = resolve_project_path("app_ui")

router = APIRouter(tags=["landing"])

_NO_STORE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate",
    "Pragma": "no-cache",
}


def _resolve_html_file(directory: Path, filename: str) -> Path:
    """Resolve an HTML asset from its configured directory or verified bundle roots."""
    target = directory / filename
    if target.is_file():
        return target
    fallback = resolve_project_path(directory.name, filename)
    if fallback.is_file():
        return fallback
    logger.error(
        "Missing frontend HTML file '%s' (checked %s, PROJECT_ROOT=%s, dir_exists=%s)",
        filename,
        target,
        PROJECT_ROOT,
        directory.exists(),
    )
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=f"Frontend asset '{directory.name}/{filename}' is not available.",
    )


def _serve_html_file(
    directory: Path,
    filename: str,
    *,
    headers: dict[str, str] | None = None,
) -> FileResponse:
    target = _resolve_html_file(directory, filename)
    return FileResponse(target, media_type="text/html", headers=headers)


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
    return _serve_html_file(LANDING_DIR, "index.html")


@router.get("/privacy", include_in_schema=False)
def serve_privacy_page():
    """Serve the PageWise Privacy Policy page."""
    return _serve_html_file(LANDING_DIR, "privacy.html")


@router.get("/terms", include_in_schema=False)
def serve_terms_page():
    """Serve the PageWise Terms of Service page."""
    return _serve_html_file(LANDING_DIR, "terms.html")


@router.get("/login", include_in_schema=False)
def serve_login_page(
    request: Request,
    pagewise_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    user: UserPublic | None = Depends(get_optional_authenticated_user),
):
    """Serve the PageWise Login / Sign Up screen (redirect to /dashboard only for valid active sessions)."""
    if user is not None:
        return RedirectResponse(url="/dashboard", status_code=303, headers=_NO_STORE_HEADERS)
    resp = _serve_html_file(APP_UI_DIR, "login.html", headers=_NO_STORE_HEADERS)
    if pagewise_session:
        _clear_stale_session_cookie(resp, request)
    return resp


@router.get("/verify-otp", include_in_schema=False)
def serve_verify_otp_page():
    """Serve the PageWise Email OTP Verification screen."""
    return _serve_html_file(APP_UI_DIR, "verify-otp.html", headers=_NO_STORE_HEADERS)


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
    return _serve_html_file(APP_UI_DIR, "dashboard.html", headers=_NO_STORE_HEADERS)


@router.get("/app-config.js", include_in_schema=False)
def get_frontend_runtime_config() -> Response:
    """Serve non-sensitive runtime API configuration for the frontend."""
    settings = get_settings()
    payload = {
        "backendUrl": settings.normalized_backend_api_url,
        "appUrl": settings.app_url,
    }
    body = f"window.__PAGEWISE_CONFIG__ = {json.dumps(payload)};"
    return Response(content=body, media_type="application/javascript", headers=_NO_STORE_HEADERS)


@router.get("/api/public-config")
def get_public_config() -> JSONResponse:
    """Expose non-sensitive workspace URL for landing page CTA routing."""
    settings = get_settings()
    return JSONResponse(
        {
            "app_url": settings.app_url,
            "backend_url": settings.normalized_backend_api_url,
            "app_name": "PageWise",
        }
    )
