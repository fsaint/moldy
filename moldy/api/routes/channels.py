"""Channel CRUD routes."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from moldy.api.routes.auth import get_current_user
from moldy.core.security import TokenData
from moldy.services.channel_service import ChannelService

router = APIRouter()


class ChannelCreate(BaseModel):
    """Channel creation request."""

    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = None


class ChannelResponse(BaseModel):
    """Channel response model."""

    id: str
    name: str
    description: str | None
    is_default: bool
    created_at: str | None
    agent_count: int | None = None


def get_channel_service() -> ChannelService:
    """Get channel service instance."""
    return ChannelService()


@router.get("", response_model=list[ChannelResponse])
async def list_channels(
    current_user: Annotated[TokenData, Depends(get_current_user)],
    service: Annotated[ChannelService, Depends(get_channel_service)],
) -> list[dict[str, Any]]:
    """List all channels with agent counts."""
    channels = await service.list_channels_with_agents()
    return channels


@router.post("", response_model=ChannelResponse, status_code=status.HTTP_201_CREATED)
async def create_channel(
    channel_data: ChannelCreate,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    service: Annotated[ChannelService, Depends(get_channel_service)],
) -> dict[str, Any]:
    """Create a new channel."""
    try:
        channel = await service.create_channel(
            name=channel_data.name,
            description=channel_data.description,
        )
        return channel.to_dict()
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        )


@router.get("/{channel_id}", response_model=ChannelResponse)
async def get_channel(
    channel_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    service: Annotated[ChannelService, Depends(get_channel_service)],
) -> dict[str, Any]:
    """Get a channel by ID or name."""
    channel = await service.get_channel(channel_id)
    if not channel:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Channel '{channel_id}' not found",
        )
    return channel.to_dict()


@router.delete("/{channel_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_channel(
    channel_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    service: Annotated[ChannelService, Depends(get_channel_service)],
) -> None:
    """Delete a channel (cannot delete default channel)."""
    try:
        deleted = await service.delete_channel(channel_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Channel '{channel_id}' not found",
            )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
