"""Pytest configuration and fixtures."""

import asyncio
import os
from collections.abc import AsyncGenerator, Generator
from typing import Any

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Set test environment
os.environ["MOLDY_ENV"] = "development"
os.environ["MOLDY_DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["MOLDY_REDIS_URL"] = "redis://localhost:6379"
os.environ["MOLDY_SECRET_KEY"] = "test-secret-key"


@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    """Create an event loop for the test session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture
async def db_engine():
    """Create a test database engine."""
    from moldy.db.models import Base

    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
    )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine) -> AsyncGenerator[AsyncSession, None]:
    """Create a test database session."""
    async_session_factory = async_sessionmaker(
        db_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with async_session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def app(db_engine):
    """Create test FastAPI application."""
    from moldy.api.app import create_app
    from moldy.db.session import async_session_factory, engine

    # Override the engine in the app
    application = create_app()

    yield application


@pytest_asyncio.fixture
async def client(app) -> AsyncGenerator[AsyncClient, None]:
    """Create test HTTP client."""
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as ac:
        yield ac


@pytest_asyncio.fixture
async def authenticated_client(client: AsyncClient) -> AsyncClient:
    """Create authenticated test HTTP client."""
    from moldy.core.security import create_access_token

    token = create_access_token({"sub": "admin"})
    client.headers["Authorization"] = f"Bearer {token}"
    return client


@pytest.fixture
def sample_agent_data() -> dict[str, Any]:
    """Sample agent creation data."""
    return {
        "name": "test-agent",
        "role": "Test agent for unit tests",
        "tools": ["browser"],
        "model": "claude-sonnet-4-20250514",
    }


@pytest.fixture
def mock_docker(mocker):
    """Mock Docker client."""
    mock = mocker.MagicMock()
    mock.containers.run.return_value = mocker.MagicMock(id="test-container-id")
    mock.containers.get.return_value = mocker.MagicMock(
        id="test-container-id",
        status="running",
    )
    mocker.patch("docker.from_env", return_value=mock)
    return mock


@pytest.fixture
def mock_redis(mocker):
    """Mock Redis client."""
    mock = mocker.MagicMock()
    mock.ping.return_value = True
    mocker.patch("redis.from_url", return_value=mock)
    return mock
