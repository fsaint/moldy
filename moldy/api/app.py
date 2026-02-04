"""FastAPI application factory."""

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from moldy import __version__
from moldy.core.config import settings
from moldy.core.exceptions import (
    AgentNotFoundError,
    AuthenticationError,
    AuthorizationError,
    MoldyError,
)
from moldy.db.session import init_db
from moldy.services.autostart_service import initialize_defaults, start_autostart_agents


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan context manager."""
    # Startup
    await init_db()
    await initialize_defaults()
    await start_autostart_agents()
    yield
    # Shutdown


def create_app() -> FastAPI:
    """Create and configure FastAPI application."""
    app = FastAPI(
        title="Moldy - Agent Orchestrator",
        description="Provision, launch, and manage autonomous AI agents in isolated Docker containers",
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if settings.is_development else None,
        redoc_url="/redoc" if settings.is_development else None,
    )

    # Configure CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if settings.is_development else [],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register exception handlers
    register_exception_handlers(app)

    # Register routes
    register_routes(app)

    return app


def register_exception_handlers(app: FastAPI) -> None:
    """Register custom exception handlers."""

    @app.exception_handler(MoldyError)
    async def moldy_error_handler(request: Request, exc: MoldyError) -> JSONResponse:
        status_code = 500
        if isinstance(exc, AgentNotFoundError):
            status_code = 404
        elif isinstance(exc, AuthenticationError):
            status_code = 401
        elif isinstance(exc, AuthorizationError):
            status_code = 403

        return JSONResponse(
            status_code=status_code,
            content={
                "error": exc.__class__.__name__,
                "message": exc.message,
                "details": exc.details,
            },
        )

    @app.exception_handler(Exception)
    async def general_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        # Log the error in production
        if settings.is_production:
            # TODO: Add proper logging
            pass

        return JSONResponse(
            status_code=500,
            content={
                "error": "InternalServerError",
                "message": "An unexpected error occurred" if settings.is_production else str(exc),
            },
        )


def register_routes(app: FastAPI) -> None:
    """Register API routes."""
    from moldy.api.routes import agents, auth, channels, health, messages, security, services, ui

    # Root redirect to chat UI
    @app.get("/", include_in_schema=False)
    async def root_redirect() -> RedirectResponse:
        """Redirect root to chat UI."""
        return RedirectResponse(url="/ui/chat", status_code=307)

    app.include_router(health.router, tags=["Health"])
    app.include_router(auth.router, prefix="/auth", tags=["Authentication"])
    app.include_router(agents.router, prefix="/agents", tags=["Agents"])
    app.include_router(messages.router, prefix="/agents", tags=["Messages"])
    app.include_router(channels.router, prefix="/channels", tags=["Channels"])
    app.include_router(services.router, tags=["Services"])
    app.include_router(security.router, prefix="/security", tags=["Security"])
    app.include_router(ui.router, prefix="/ui", tags=["UI"])


# Create app instance for uvicorn
app = create_app()
