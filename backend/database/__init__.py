"""Supabase database package for PageWise."""

from backend.database.supabase_client import (
    REQUIRED_TABLES,
    SupabaseConfigurationError,
    SupabaseConnectionError,
    SupabaseStatus,
    check_supabase_connection,
    ensure_supabase_ready,
    get_optional_supabase_client,
    get_supabase_client,
    has_any_supabase_config,
    is_service_role_configured,
    is_supabase_ready,
    reset_supabase_client,
    require_supabase_client,
    resolve_supabase_repository,
)

__all__ = [
    "REQUIRED_TABLES",
    "SupabaseConfigurationError",
    "SupabaseConnectionError",
    "SupabaseStatus",
    "check_supabase_connection",
    "ensure_supabase_ready",
    "get_optional_supabase_client",
    "get_supabase_client",
    "has_any_supabase_config",
    "is_service_role_configured",
    "is_supabase_ready",
    "reset_supabase_client",
    "require_supabase_client",
    "resolve_supabase_repository",
]
