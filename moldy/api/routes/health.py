"""Health check endpoint."""

from typing import Any

from fastapi import APIRouter

from moldy import __version__
from moldy.core.config import settings

router = APIRouter()


@router.get("/health")
async def health_check() -> dict[str, Any]:
    """Health check endpoint."""
    return {
        "status": "healthy",
        "version": __version__,
        "environment": settings.env,
    }


@router.get("/health/detailed")
async def detailed_health_check() -> dict[str, Any]:
    """Detailed health check with component status."""
    components = {}

    # Check database
    try:
        from moldy.db.session import engine

        async with engine.connect() as conn:
            await conn.execute("SELECT 1")
        components["database"] = {"status": "healthy"}
    except Exception as e:
        components["database"] = {"status": "unhealthy", "error": str(e)}

    # Check Redis
    try:
        import redis

        r = redis.from_url(settings.redis_url, socket_connect_timeout=2)
        r.ping()
        components["redis"] = {"status": "healthy"}
    except Exception as e:
        components["redis"] = {"status": "unhealthy", "error": str(e)}

    # Check Docker
    try:
        import docker

        client = docker.from_env()
        client.ping()
        components["docker"] = {"status": "healthy"}
    except Exception as e:
        components["docker"] = {"status": "unhealthy", "error": str(e)}

    overall_status = (
        "healthy"
        if all(c.get("status") == "healthy" for c in components.values())
        else "degraded"
    )

    return {
        "status": overall_status,
        "version": __version__,
        "environment": settings.env,
        "components": components,
    }
