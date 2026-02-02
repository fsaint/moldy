"""Integration tests for Agent CRUD operations."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health_check(client: AsyncClient):
    """Test health endpoint."""
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "version" in data


@pytest.mark.asyncio
async def test_auth_login(client: AsyncClient):
    """Test authentication."""
    response = await client.post(
        "/auth/token",
        data={"username": "admin", "password": "admin"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"


@pytest.mark.asyncio
async def test_auth_login_invalid(client: AsyncClient):
    """Test authentication with invalid credentials."""
    response = await client.post(
        "/auth/token",
        data={"username": "admin", "password": "wrong"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_create_agent(authenticated_client: AsyncClient, sample_agent_data: dict):
    """Test agent creation."""
    response = await authenticated_client.post("/agents", json=sample_agent_data)
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == sample_agent_data["name"]
    assert data["role"] == sample_agent_data["role"]
    assert data["status"] == "created"


@pytest.mark.asyncio
async def test_create_agent_unauthorized(client: AsyncClient, sample_agent_data: dict):
    """Test agent creation without auth."""
    response = await client.post("/agents", json=sample_agent_data)
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_agents(authenticated_client: AsyncClient, sample_agent_data: dict):
    """Test listing agents."""
    # Create an agent first
    await authenticated_client.post("/agents", json=sample_agent_data)

    response = await authenticated_client.get("/agents")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 1


@pytest.mark.asyncio
async def test_get_agent(authenticated_client: AsyncClient, sample_agent_data: dict):
    """Test getting a specific agent."""
    # Create agent
    create_response = await authenticated_client.post("/agents", json=sample_agent_data)
    agent_id = create_response.json()["id"]

    # Get agent by ID
    response = await authenticated_client.get(f"/agents/{agent_id}")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == agent_id


@pytest.mark.asyncio
async def test_get_agent_by_name(authenticated_client: AsyncClient, sample_agent_data: dict):
    """Test getting agent by name."""
    # Create agent
    await authenticated_client.post("/agents", json=sample_agent_data)

    # Get agent by name
    response = await authenticated_client.get(f"/agents/{sample_agent_data['name']}")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == sample_agent_data["name"]


@pytest.mark.asyncio
async def test_get_agent_not_found(authenticated_client: AsyncClient):
    """Test getting non-existent agent."""
    response = await authenticated_client.get("/agents/nonexistent-id")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_update_agent(authenticated_client: AsyncClient, sample_agent_data: dict):
    """Test updating an agent."""
    # Create agent
    create_response = await authenticated_client.post("/agents", json=sample_agent_data)
    agent_id = create_response.json()["id"]

    # Update agent
    update_data = {"role": "Updated role", "tools": ["browser", "file"]}
    response = await authenticated_client.patch(f"/agents/{agent_id}", json=update_data)
    assert response.status_code == 200
    data = response.json()
    assert data["role"] == "Updated role"
    assert "file" in data["tools"]


@pytest.mark.asyncio
async def test_delete_agent(authenticated_client: AsyncClient, sample_agent_data: dict):
    """Test deleting an agent."""
    # Create agent
    create_response = await authenticated_client.post("/agents", json=sample_agent_data)
    agent_id = create_response.json()["id"]

    # Delete agent
    response = await authenticated_client.delete(f"/agents/{agent_id}")
    assert response.status_code == 204

    # Verify deletion
    get_response = await authenticated_client.get(f"/agents/{agent_id}")
    assert get_response.status_code == 404


@pytest.mark.asyncio
async def test_duplicate_agent_name(authenticated_client: AsyncClient, sample_agent_data: dict):
    """Test creating agent with duplicate name."""
    # Create first agent
    await authenticated_client.post("/agents", json=sample_agent_data)

    # Try to create duplicate
    response = await authenticated_client.post("/agents", json=sample_agent_data)
    assert response.status_code == 409
