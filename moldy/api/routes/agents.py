"""Agent CRUD routes."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from moldy.api.routes.auth import get_current_user
from moldy.core.exceptions import AgentAlreadyExistsError, AgentNotFoundError, AgentStateError
from moldy.core.security import TokenData
from moldy.services.agent_registry import AgentRegistry

router = APIRouter()


class AgentCreate(BaseModel):
    """Agent creation request."""

    name: str = Field(..., min_length=1, max_length=255)
    role: str = Field(..., min_length=1)
    tools: list[str] = Field(default_factory=list)
    model: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    auto_start: bool = False
    channels: list[str] = Field(default_factory=lambda: ["general"])


class AgentUpdate(BaseModel):
    """Agent update request."""

    role: str | None = None
    tools: list[str] | None = None
    model: str | None = None
    config: dict[str, Any] | None = None
    auto_start: bool | None = None
    channels: list[str] | None = None


class AgentResponse(BaseModel):
    """Agent response model."""

    id: str
    name: str
    role: str
    status: str
    tools: list[str]
    model: str | None
    container_id: str | None
    created_at: str | None
    updated_at: str | None
    error_message: str | None = None
    auto_start: bool = False
    channels: list[str] = Field(default_factory=lambda: ["general"])


def get_registry() -> AgentRegistry:
    """Get agent registry instance."""
    return AgentRegistry()


@router.post("", response_model=AgentResponse, status_code=status.HTTP_201_CREATED)
async def create_agent(
    agent_data: AgentCreate,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[AgentRegistry, Depends(get_registry)],
) -> dict[str, Any]:
    """Create a new agent."""
    try:
        agent = await registry.create_agent(
            name=agent_data.name,
            role=agent_data.role,
            tools=agent_data.tools,
            model=agent_data.model,
            config=agent_data.config,
            auto_start=agent_data.auto_start,
            channels=agent_data.channels,
        )
        return agent.to_dict()
    except AgentAlreadyExistsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Agent with name '{agent_data.name}' already exists",
        )


@router.get("", response_model=list[AgentResponse])
async def list_agents(
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[AgentRegistry, Depends(get_registry)],
    status: str | None = None,
) -> list[dict[str, Any]]:
    """List all agents."""
    agents = await registry.list_agents(status=status)
    return [agent.to_dict() for agent in agents]


@router.get("/status/all")
async def get_all_agent_statuses(
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[AgentRegistry, Depends(get_registry)],
) -> dict[str, Any]:
    """Get status of all agents (for polling fallback)."""
    agents = await registry.list_agents()
    return {
        "agents": [
            {
                "id": str(a.id),
                "name": a.name,
                "status": a.status,
                "last_active_at": a.last_active_at.isoformat() if a.last_active_at else None,
            }
            for a in agents
        ]
    }


@router.get("/{agent_id}", response_model=AgentResponse)
async def get_agent(
    agent_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[AgentRegistry, Depends(get_registry)],
) -> dict[str, Any]:
    """Get agent by ID or name."""
    try:
        agent = await registry.get_agent(agent_id)
        return agent.to_dict()
    except AgentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{agent_id}' not found",
        )


@router.patch("/{agent_id}", response_model=AgentResponse)
async def update_agent(
    agent_id: str,
    agent_data: AgentUpdate,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[AgentRegistry, Depends(get_registry)],
) -> dict[str, Any]:
    """Update an agent."""
    try:
        agent = await registry.update_agent(
            agent_id,
            role=agent_data.role,
            tools=agent_data.tools,
            model=agent_data.model,
            config=agent_data.config,
            auto_start=agent_data.auto_start,
            channels=agent_data.channels,
        )
        return agent.to_dict()
    except AgentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{agent_id}' not found",
        )


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(
    agent_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[AgentRegistry, Depends(get_registry)],
) -> None:
    """Delete an agent."""
    try:
        await registry.delete_agent(agent_id)
    except AgentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{agent_id}' not found",
        )


@router.post("/{agent_id}/start", response_model=AgentResponse)
async def start_agent(
    agent_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[AgentRegistry, Depends(get_registry)],
) -> dict[str, Any]:
    """Start an agent's container."""
    try:
        agent = await registry.start_agent(agent_id)
        return agent.to_dict()
    except AgentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{agent_id}' not found",
        )
    except AgentStateError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=e.message,
        )


@router.post("/{agent_id}/stop", response_model=AgentResponse)
async def stop_agent(
    agent_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[AgentRegistry, Depends(get_registry)],
) -> dict[str, Any]:
    """Stop an agent's container."""
    try:
        agent = await registry.stop_agent(agent_id)
        return agent.to_dict()
    except AgentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{agent_id}' not found",
        )
    except AgentStateError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=e.message,
        )


@router.post("/{agent_id}/restart", response_model=AgentResponse)
async def restart_agent(
    agent_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[AgentRegistry, Depends(get_registry)],
) -> dict[str, Any]:
    """Restart an agent's container."""
    try:
        agent = await registry.restart_agent(agent_id)
        return agent.to_dict()
    except AgentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{agent_id}' not found",
        )


@router.post("/{agent_id}/kill", response_model=AgentResponse)
async def kill_agent(
    agent_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[AgentRegistry, Depends(get_registry)],
) -> dict[str, Any]:
    """Emergency kill an agent."""
    try:
        agent = await registry.kill_agent(agent_id)
        return agent.to_dict()
    except AgentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{agent_id}' not found",
        )
