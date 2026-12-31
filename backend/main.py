"""FastAPI entrypoint for the PageWise backend."""

from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

if os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"):
    os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

from backend.config import PROJECT_ROOT, get_settings, resolve_project_path
from backend.database.supabase_client import (
    SupabaseConfigurationError,
    SupabaseConnectionError,
    check_supabase_connection,
    has_any_supabase_config,
    is_supabase_ready,
    reset_supabase_client,
)
from backend.routes.auth import router as auth_router
from backend.routes.chat import router as chat_router
from backend.routes.dashboard import router as dashboard_router
from backend.routes.health import router as health_router
from backend.routes.landing import router as landing_router
from backend.routes.quiz import router as quiz_router
from backend.routes.summary import router as summary_router
from backend.routes.upload import router as upload_router

logger = logging.getLogger("pagewise.app")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure storage directories exist and probe optional Supabase readiness."""
    settings = get_settings()
    settings.resolved_data_dir.mkdir(parents=True, exist_ok=True)
    settings.resolved_chroma_dir.mkdir(parents=True, exist_ok=True)
    logger.info(
        "PageWise startup: env=%s production=%s vercel=%s render=%s data_dir=%s chroma_dir=%s embedding_model=%s groq_configured=%s resend_configured=%s smtp_configured=%s auth_secret_configured=%s",
        settings.app_env,
        settings.is_production,
        settings.is_vercel,
        settings.is_render,
        settings.resolved_data_dir,
        settings.resolved_chroma_dir,
        settings.embedding_model,
        settings.is_groq_configured,
        settings.is_resend_configured,
        settings.is_smtp_configured,
        settings.is_auth_secret_configured,
    )
    if settings.is_render and (
        not Path(settings.data_dir).is_absolute() or not Path(settings.chroma_persist_dir).is_absolute()
    ):
        logger.warning(
            "Render ephemeral storage active (data_dir=%s, chroma_dir=%s). Mount a Render Persistent Disk and set absolute DATA_DIR and CHROMA_PERSIST_DIR so uploaded PDFs and ChromaDB vectors survive restarts.",
            settings.resolved_data_dir,
            settings.resolved_chroma_dir,
        )
    if settings.is_production and not settings.is_auth_secret_configured:
        logger.warning(
            "AUTH_SECRET_KEY is not configured in production; sessions may be invalidated across restarts."
        )
    if settings.is_production and not (settings.is_resend_configured or settings.is_smtp_configured):
        logger.warning(
            "Neither RESEND_API_KEY nor SMTP is configured in production; OTP email delivery will fail instead of using dev console mode."
        )
    if has_any_supabase_config():
        ready = is_supabase_ready(force_refresh=True)
        sb_status = check_supabase_connection()
        logger.info(
            "Supabase configured=%s schema_ready=%s service_role_configured=%s rls_blocked=%s",
            True,
            sb_status.schema_ready,
            sb_status.service_role_configured,
            sb_status.rls_blocked,
        )
        if not ready and sb_status.error:
            logger.error("Supabase configured but not operational (503 on DB routes): %s", sb_status.error)
    yield
    reset_supabase_client()


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="AI-Powered PDF Learning and Document Assistant (RAG Backend)",
        lifespan=lifespan,
    )

    @app.exception_handler(SupabaseConfigurationError)
    @app.exception_handler(SupabaseConnectionError)
    async def _handle_supabase_unavailable(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": str(exc)},
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.parsed_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(dashboard_router)
    app.include_router(quiz_router)
    app.include_router(upload_router)
    app.include_router(chat_router)
    app.include_router(summary_router)
    app.include_router(landing_router)

    landing_index = resolve_project_path("landing", "index.html")
    if not landing_index.is_file():
        logger.warning("Landing index file not found at startup: %s", landing_index)

    landing_assets = resolve_project_path("landing", "assets")
    if landing_assets.is_dir():
        app.mount("/landing/assets", StaticFiles(directory=str(landing_assets)), name="landing-assets")
    else:
        logger.warning("Landing static assets directory missing: %s", landing_assets)

    app_ui_assets = resolve_project_path("app_ui", "assets")
    if app_ui_assets.is_dir():
        app.mount("/app-ui/assets", StaticFiles(directory=str(app_ui_assets)), name="app-ui-assets")
    else:
        logger.warning("App UI static assets directory missing: %s", app_ui_assets)

    return app


app = create_app()
