"""Thread-safe singleton Supabase client, health probe, and FastAPI dependencies."""

from dataclasses import dataclass
import logging
import threading
import time
from typing import Any, Optional
from urllib.parse import urlparse

from fastapi import HTTPException, status

from backend.config import get_settings

logger = logging.getLogger("pagewise.supabase")

REQUIRED_TABLES: tuple[str, ...] = (
    "user_profiles",
    "otp_verifications",
    "documents",
    "chat_messages",
    "document_summaries",
    "quizzes",
    "quiz_questions",
    "quiz_attempts",
    "learning_analytics",
    "user_activities",
)


class SupabaseConfigurationError(RuntimeError):
    """Raised when Supabase URL or API key is missing or malformed."""


class SupabaseConnectionError(RuntimeError):
    """Raised when Supabase client initialization, permissions, or query execution fails."""


@dataclass(frozen=True)
class SupabaseStatus:
    """Safe, credential-free status summary for Supabase connectivity, RLS, and schema."""

    configured: bool
    connected: bool
    schema_ready: bool
    service_role_configured: bool = False
    rls_blocked: bool = False
    missing_tables: tuple[str, ...] = ()
    error: Optional[str] = None


_client_lock = threading.RLock()
_cached_client: Optional[Any] = None
_cached_signature: Optional[tuple[str, str]] = None
_status_cache_lock = threading.Lock()
_cached_status: Optional[SupabaseStatus] = None
_cached_status_sig: Optional[tuple[str, str]] = None
_cached_status_ts: float = 0.0
_READY_CACHE_TTL_SECONDS = 30.0


def _active_credentials() -> tuple[str, str]:
    settings = get_settings()
    url = (settings.supabase_url or "").strip().rstrip("/")
    service_key = (getattr(settings, "supabase_service_role_key", "") or "").strip()
    key = service_key or (settings.supabase_key or "").strip()
    return url, key


def has_any_supabase_config() -> bool:
    """Return True if any Supabase URL or key has been configured in settings."""
    settings = get_settings()
    return bool(
        (settings.supabase_url or "").strip()
        or (settings.supabase_key or "").strip()
        or (getattr(settings, "supabase_service_role_key", "") or "").strip()
    )


def is_service_role_configured() -> bool:
    """Return True when a backend-only secret/service_role key is configured."""
    settings = get_settings()
    service_key = (getattr(settings, "supabase_service_role_key", "") or "").strip()
    if service_key:
        return True
    key = (settings.supabase_key or "").strip()
    return key.startswith("sb_secret_")


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise SupabaseConfigurationError(
            "SUPABASE_URL must be a valid http:// or https:// project URL."
        )


def sanitize_supabase_error(exc: Exception) -> str:
    """Return error text stripped of configured Supabase URL or key material."""
    message = str(exc) or exc.__class__.__name__
    settings = get_settings()
    for secret in (
        (settings.supabase_url or "").strip().rstrip("/"),
        (settings.supabase_key or "").strip(),
        (getattr(settings, "supabase_service_role_key", "") or "").strip(),
    ):
        if secret and len(secret) > 6:
            message = message.replace(secret, "[REDACTED]")
    return message


def reset_supabase_client() -> None:
    """Clear cached client and readiness state (used on shutdown or test resets)."""
    global _cached_client, _cached_signature, _cached_status, _cached_status_sig, _cached_status_ts
    with _client_lock:
        _cached_client = None
        _cached_signature = None
    with _status_cache_lock:
        _cached_status = None
        _cached_status_sig = None
        _cached_status_ts = 0.0


def get_supabase_client() -> Any:
    """Return the shared configured Supabase SDK client singleton."""
    global _cached_client, _cached_signature

    settings = get_settings()
    if not settings.is_supabase_configured and not is_service_role_configured():
        raise SupabaseConfigurationError(
            "Supabase is partially or improperly configured. Set SUPABASE_URL, SUPABASE_KEY, and backend-only SUPABASE_SERVICE_ROLE_KEY in .env."
        )

    url, key = _active_credentials()
    if not url or not key:
        raise SupabaseConfigurationError(
            "Supabase URL and key are required. Check SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env."
        )
    _validate_url(url)
    signature = (url, key)

    with _client_lock:
        if _cached_client is not None and _cached_signature == signature:
            return _cached_client

        try:
            from supabase import ClientOptions, create_client
        except ImportError as exc:
            raise SupabaseConnectionError(
                "Official supabase package is not installed. Run pip install supabase==2.34.2."
            ) from exc

        try:
            options = ClientOptions(
                auto_refresh_token=False,
                persist_session=False,
                postgrest_client_timeout=10,
            )
            client = create_client(url, key, options=options)
        except Exception as exc:
            safe_err = sanitize_supabase_error(exc)
            logger.error("Failed to initialize Supabase client: %s", safe_err)
            raise SupabaseConnectionError(
                f"Failed to initialize Supabase client: {safe_err}"
            ) from exc

        _cached_client = client
        _cached_signature = signature
        return _cached_client


def _is_missing_table_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "pgrst205" in msg or "could not find the table" in msg or "does not exist" in msg


def is_rls_or_permission_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "42501" in msg or "permission denied" in msg or "row-level security" in msg


def check_supabase_connection(client: Optional[Any] = None) -> SupabaseStatus:
    """Verify Supabase reachability, schema tables, and backend write/RLS permissions."""
    service_role_ok = is_service_role_configured()
    if not has_any_supabase_config():
        return SupabaseStatus(
            configured=False,
            connected=False,
            schema_ready=False,
            service_role_configured=False,
            missing_tables=REQUIRED_TABLES,
            error="Supabase credentials are not configured.",
        )

    try:
        sb = client or get_supabase_client()
    except (SupabaseConfigurationError, SupabaseConnectionError) as exc:
        return SupabaseStatus(
            configured=True,
            connected=False,
            schema_ready=False,
            service_role_configured=service_role_ok,
            missing_tables=REQUIRED_TABLES,
            error=str(exc),
        )

    missing: list[str] = []
    rls_blocked = False
    for table_name in REQUIRED_TABLES:
        try:
            # Lightweight zero-row check verifying table availability & access.
            sb.table(table_name).select("*", count="exact").limit(0).execute()
        except Exception as exc:
            if _is_missing_table_error(exc):
                missing.append(table_name)
                continue
            if is_rls_or_permission_error(exc):
                rls_blocked = True
                continue
            safe_err = sanitize_supabase_error(exc)
            logger.warning("Supabase connectivity check failed on %s: %s", table_name, safe_err)
            return SupabaseStatus(
                configured=True,
                connected=False,
                schema_ready=False,
                service_role_configured=service_role_ok,
                missing_tables=tuple(missing),
                error=safe_err,
            )

    schema_ready = len(missing) == 0
    error_msg: Optional[str] = None
    if not schema_ready:
        error_msg = (
            "Supabase connected, but schema tables are missing. Run "
            "backend/database/migrations/001_initial_schema.sql and "
            "002_enable_rls_and_isolation.sql in the Supabase SQL Editor."
        )
    elif rls_blocked:
        error_msg = (
            "Supabase database access was denied by Row-Level Security (RLS) or missing "
            "backend service credentials. Configure backend-only SUPABASE_SERVICE_ROLE_KEY in .env."
        )

    return SupabaseStatus(
        configured=True,
        connected=True,
        schema_ready=schema_ready,
        service_role_configured=service_role_ok,
        rls_blocked=rls_blocked,
        missing_tables=tuple(missing),
        error=error_msg,
    )


def get_cached_supabase_status(force_refresh: bool = False) -> SupabaseStatus:
    """Return cached SupabaseStatus within TTL so error checks stay fast."""
    global _cached_status, _cached_status_sig, _cached_status_ts

    if not has_any_supabase_config():
        return SupabaseStatus(
            configured=False,
            connected=False,
            schema_ready=False,
            service_role_configured=False,
            missing_tables=REQUIRED_TABLES,
            error="Supabase credentials are not configured.",
        )

    sig = _active_credentials()
    now = time.monotonic()
    with _status_cache_lock:
        if (
            not force_refresh
            and _cached_status is not None
            and _cached_status_sig == sig
            and (now - _cached_status_ts) < _READY_CACHE_TTL_SECONDS
        ):
            return _cached_status

    status_obj = check_supabase_connection()
    with _status_cache_lock:
        _cached_status = status_obj
        _cached_status_sig = sig
        _cached_status_ts = time.monotonic()
    return status_obj


def is_supabase_ready(force_refresh: bool = False) -> bool:
    """Return True if Supabase is configured, reachable, schema exists, and backend can access tables."""
    status_obj = get_cached_supabase_status(force_refresh=force_refresh)
    return bool(
        status_obj.configured
        and status_obj.connected
        and status_obj.schema_ready
        and not status_obj.rls_blocked
    )


def ensure_supabase_ready() -> None:
    """Enforce Supabase availability whenever Supabase is configured; never fall back silently."""
    if not has_any_supabase_config():
        return
    if is_supabase_ready():
        return
    status_obj = get_cached_supabase_status()
    reason = status_obj.error or "Supabase database is configured but unavailable."
    logger.error("Supabase database operation blocked: %s", reason)
    raise SupabaseConnectionError(reason)


def resolve_supabase_repository(override_repo: Optional[Any], repo_factory) -> Optional[Any]:
    """Return Supabase repository when configured and ready; fail closed if misconfigured/blocked."""
    if override_repo is not None:
        return override_repo
    if not has_any_supabase_config():
        return None
    ensure_supabase_ready()
    return repo_factory()


def mark_supabase_schema_unavailable() -> None:
    """Invalidate cached readiness when a missing-table or permission error occurs at runtime."""
    global _cached_status, _cached_status_ts
    with _status_cache_lock:
        _cached_status = None
        _cached_status_ts = 0.0


def require_supabase_client() -> Any:
    """FastAPI dependency returning the singleton Supabase client or HTTP 503."""
    try:
        return get_supabase_client()
    except (SupabaseConfigurationError, SupabaseConnectionError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


def get_optional_supabase_client() -> Optional[Any]:
    """FastAPI dependency returning the Supabase client when configured, else None."""
    if not has_any_supabase_config():
        return None
    try:
        return get_supabase_client()
    except (SupabaseConfigurationError, SupabaseConnectionError) as exc:
        logger.warning("Optional Supabase client unavailable: %s", exc)
        return None
