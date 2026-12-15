"""FastAPI entrypoint for the PageWise backend."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
from pathlib import Path
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from backend.config import PROJECT_ROOT, get_settings
from backend.routes.auth import router as auth_router
from backend.routes.chat import router as chat_router
from backend.routes.dashboard import router as dashboard_router
from backend.routes.health import router as health_router
from backend.routes.landing import router as landing_router
from backend.routes.quiz import router as quiz_router
from backend.routes.summary import router as summary_router
from backend.routes.upload import router as upload_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure required storage directories exist on startup."""
    settings = get_settings()
    settings.resolved_data_dir.mkdir(parents=True, exist_ok=True)
    settings.resolved_chroma_dir.mkdir(parents=True, exist_ok=True)
    yield


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="AI-Powered PDF Learning and Document Assistant (RAG Backend)",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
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

    landing_assets = PROJECT_ROOT / "landing" / "assets"
    if landing_assets.exists():
        app.mount("/landing/assets", StaticFiles(directory=str(landing_assets)), name="landing-assets")

    app_ui_assets = PROJECT_ROOT / "app_ui" / "assets"
    app_ui_assets.mkdir(parents=True, exist_ok=True)
    app.mount("/app-ui/assets", StaticFiles(directory=str(app_ui_assets)), name="app-ui-assets")

    return app


app = create_app()
