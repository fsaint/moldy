"""Integration tests for container lifecycle management."""

import pytest
from unittest.mock import MagicMock, patch


@pytest.fixture
def mock_docker_client():
    """Create a mock Docker client."""
    with patch("docker.from_env") as mock:
        client = MagicMock()
        mock.return_value = client
        yield client


@pytest.mark.asyncio
async def test_create_agent_container(mock_docker_client):
    """Test creating an agent container."""
    from moldy.db.models import Agent
    from moldy.services.docker_runtime import DockerRuntime

    # Setup mock
    mock_container = MagicMock()
    mock_container.id = "test-container-123"
    mock_docker_client.containers.run.return_value = mock_container
    mock_docker_client.containers.get.side_effect = Exception("Not found")

    runtime = DockerRuntime()
    agent = Agent(
        id="agent-123",
        name="test-agent",
        role="Test role",
        tools=["browser"],
        model="claude-sonnet-4-20250514",
    )

    container_id = await runtime.create_agent_container(agent)
    assert container_id == "test-container-123"

    # Verify security hardening options
    call_kwargs = mock_docker_client.containers.run.call_args.kwargs
    assert call_kwargs["read_only"] is True
    assert call_kwargs["privileged"] is False
    assert "ALL" in call_kwargs["cap_drop"]


@pytest.mark.asyncio
async def test_stop_container(mock_docker_client):
    """Test stopping a container."""
    from moldy.services.docker_runtime import DockerRuntime

    mock_container = MagicMock()
    mock_docker_client.containers.get.return_value = mock_container

    runtime = DockerRuntime()
    await runtime.stop_container("test-container-123")

    mock_container.stop.assert_called_once()


@pytest.mark.asyncio
async def test_kill_container(mock_docker_client):
    """Test force killing a container."""
    from moldy.services.docker_runtime import DockerRuntime

    mock_container = MagicMock()
    mock_docker_client.containers.get.return_value = mock_container

    runtime = DockerRuntime()
    await runtime.kill_container("test-container-123")

    mock_container.kill.assert_called_once()


@pytest.mark.asyncio
async def test_restart_container(mock_docker_client):
    """Test restarting a container."""
    from moldy.services.docker_runtime import DockerRuntime

    mock_container = MagicMock()
    mock_docker_client.containers.get.return_value = mock_container

    runtime = DockerRuntime()
    await runtime.restart_container("test-container-123")

    mock_container.restart.assert_called_once()


@pytest.mark.asyncio
async def test_get_container_status(mock_docker_client):
    """Test getting container status."""
    from moldy.services.docker_runtime import DockerRuntime

    mock_container = MagicMock()
    mock_container.id = "test-container-123"
    mock_container.name = "moldy-agent-test"
    mock_container.status = "running"
    mock_container.attrs = {
        "State": {
            "Health": {"Status": "healthy"},
            "StartedAt": "2024-01-01T00:00:00Z",
        }
    }
    mock_docker_client.containers.get.return_value = mock_container

    runtime = DockerRuntime()
    status = await runtime.get_container_status("test-container-123")

    assert status["id"] == "test-container-123"
    assert status["status"] == "running"
    assert status["health"] == "healthy"


@pytest.mark.asyncio
async def test_list_agent_containers(mock_docker_client):
    """Test listing all agent containers."""
    from moldy.services.docker_runtime import DockerRuntime

    mock_container = MagicMock()
    mock_container.id = "test-container-123"
    mock_container.name = "moldy-agent-test"
    mock_container.status = "running"
    mock_container.labels = {
        "moldy.agent.id": "agent-123",
        "moldy.agent.name": "test-agent",
    }
    mock_docker_client.containers.list.return_value = [mock_container]

    runtime = DockerRuntime()
    containers = await runtime.list_agent_containers()

    assert len(containers) == 1
    assert containers[0]["agent_id"] == "agent-123"


@pytest.mark.asyncio
async def test_verify_hardening(mock_docker_client):
    """Test verifying container security hardening."""
    from moldy.services.docker_runtime import DockerRuntime

    mock_container = MagicMock()
    mock_container.attrs = {
        "HostConfig": {
            "ReadonlyRootfs": True,
            "Privileged": False,
            "CapDrop": ["ALL"],
            "Memory": 536870912,  # 512MB
            "CpuQuota": 50000,
        }
    }
    mock_docker_client.containers.get.return_value = mock_container

    runtime = DockerRuntime()
    hardening = await runtime.verify_hardening("test-container-123")

    assert hardening["read_only_rootfs"] is True
    assert hardening["privileged_disabled"] is True
    assert hardening["capabilities_dropped"] is True
    assert hardening["memory_limited"] is True
    assert hardening["cpu_limited"] is True


@pytest.mark.asyncio
async def test_container_not_found(mock_docker_client):
    """Test handling container not found."""
    from docker.errors import NotFound
    from moldy.core.exceptions import ContainerNotFoundError
    from moldy.services.docker_runtime import DockerRuntime

    mock_docker_client.containers.get.side_effect = NotFound("Container not found")

    runtime = DockerRuntime()

    with pytest.raises(ContainerNotFoundError):
        await runtime.stop_container("nonexistent-container")
