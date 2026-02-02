"""Message routes for agent communication."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from moldy.api.routes.auth import get_current_user
from moldy.core.exceptions import AgentNotFoundError, AgentStateError
from moldy.core.security import TokenData
from moldy.services.agent_registry import AgentRegistry
from moldy.services.message_queue import MessageQueue

router = APIRouter()


class MessageRequest(BaseModel):
    """Message request model."""

    text: str = Field(..., min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MessageResponse(BaseModel):
    """Message response model."""

    id: str
    agent_id: str
    response: str
    tool_calls: list[dict[str, Any]] = []
    metadata: dict[str, Any] = {}


def get_registry() -> AgentRegistry:
    """Get agent registry instance."""
    return AgentRegistry()


def get_queue() -> MessageQueue:
    """Get message queue instance."""
    return MessageQueue()


@router.post("/{agent_id}/message", response_model=MessageResponse)
async def send_message(
    agent_id: str,
    message: MessageRequest,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[AgentRegistry, Depends(get_registry)],
    queue: Annotated[MessageQueue, Depends(get_queue)],
) -> dict[str, Any]:
    """Send a message to an agent."""
    # Verify agent exists
    try:
        agent = await registry.get_agent(agent_id)
    except AgentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{agent_id}' not found",
        )

    # Check agent is running
    if agent.status != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Agent '{agent_id}' is not running (status: {agent.status})",
        )

    # Send message through queue
    try:
        result = await queue.send_message(
            agent_id=agent.id,
            text=message.text,
            metadata=message.metadata,
        )
        return result
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to send message: {e}",
        )


@router.get("/{agent_id}/messages")
async def get_messages(
    agent_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[AgentRegistry, Depends(get_registry)],
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Get message history for an agent."""
    try:
        agent = await registry.get_agent(agent_id)
    except AgentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{agent_id}' not found",
        )

    messages = await registry.get_agent_messages(agent.id, limit=limit, offset=offset)

    return {
        "agent_id": agent.id,
        "messages": messages,
        "total": len(messages),
        "limit": limit,
        "offset": offset,
    }
