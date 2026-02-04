"""Channel service - manages channel operations."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from moldy.db.models import Agent, Channel
from moldy.db.session import get_db_context


class ChannelService:
    """Service for managing channels."""

    async def ensure_default_channel(self) -> Channel:
        """Create the default 'general' channel if it doesn't exist."""
        async with get_db_context() as session:
            result = await session.execute(
                select(Channel).where(Channel.name == "general")
            )
            channel = result.scalar_one_or_none()

            if not channel:
                channel = Channel(
                    name="general",
                    description="Default channel for all agents",
                    is_default=True,
                )
                session.add(channel)
                await session.flush()
                await session.refresh(channel)

            return channel

    async def list_channels(self) -> list[Channel]:
        """List all channels."""
        async with get_db_context() as session:
            result = await session.execute(
                select(Channel).order_by(Channel.is_default.desc(), Channel.name)
            )
            return list(result.scalars().all())

    async def list_channels_with_agents(self) -> list[dict[str, Any]]:
        """List all channels with their agent counts."""
        async with get_db_context() as session:
            # Get all channels
            result = await session.execute(
                select(Channel).order_by(Channel.is_default.desc(), Channel.name)
            )
            channels = list(result.scalars().all())

            # Get all agents to count by channel
            agent_result = await session.execute(select(Agent))
            agents = list(agent_result.scalars().all())

            # Build channel data with agent counts
            channel_data = []
            for channel in channels:
                agent_count = sum(
                    1 for a in agents
                    if channel.name in a.config.get("channels", ["general"])
                )
                channel_dict = channel.to_dict()
                channel_dict["agent_count"] = agent_count
                channel_data.append(channel_dict)

            return channel_data

    async def get_channel(self, channel_id: str) -> Channel | None:
        """Get a channel by ID or name."""
        async with get_db_context() as session:
            # Try by ID first
            result = await session.execute(
                select(Channel).where(Channel.id == channel_id)
            )
            channel = result.scalar_one_or_none()

            if not channel:
                # Try by name
                result = await session.execute(
                    select(Channel).where(Channel.name == channel_id)
                )
                channel = result.scalar_one_or_none()

            return channel

    async def create_channel(
        self,
        name: str,
        description: str | None = None,
    ) -> Channel:
        """Create a new channel."""
        async with get_db_context() as session:
            channel = Channel(
                name=name,
                description=description,
                is_default=False,
            )

            try:
                session.add(channel)
                await session.flush()
                await session.refresh(channel)
                return channel
            except IntegrityError:
                raise ValueError(f"Channel '{name}' already exists")

    async def delete_channel(self, channel_id: str) -> bool:
        """Delete a channel (cannot delete default channel)."""
        async with get_db_context() as session:
            result = await session.execute(
                select(Channel).where(Channel.id == channel_id)
            )
            channel = result.scalar_one_or_none()

            if not channel:
                return False

            if channel.is_default:
                raise ValueError("Cannot delete the default channel")

            await session.delete(channel)
            return True

    async def get_agents_in_channel(self, channel_name: str) -> list[Agent]:
        """Get all agents in a specific channel."""
        async with get_db_context() as session:
            result = await session.execute(select(Agent))
            agents = list(result.scalars().all())

            # Filter agents by channel membership
            return [
                a for a in agents
                if channel_name in a.config.get("channels", ["general"])
            ]

    async def get_channels_with_agents(self) -> list[dict[str, Any]]:
        """Get all channels with their agents for the UI sidebar."""
        async with get_db_context() as session:
            # Get all channels
            result = await session.execute(
                select(Channel).order_by(Channel.is_default.desc(), Channel.name)
            )
            channels = list(result.scalars().all())

            # Get all agents
            agent_result = await session.execute(
                select(Agent).order_by(Agent.name)
            )
            agents = list(agent_result.scalars().all())

            # Group agents by channel
            channel_data = []
            for channel in channels:
                channel_agents = [
                    {
                        "id": str(a.id),
                        "name": a.name,
                        "status": a.status,
                        "role": a.role,
                        "auto_start": a.auto_start,
                        "last_active_at": a.last_active_at.isoformat() if a.last_active_at else None,
                    }
                    for a in agents
                    if channel.name in a.config.get("channels", ["general"])
                ]
                channel_dict = channel.to_dict()
                channel_dict["agents"] = channel_agents
                channel_data.append(channel_dict)

            return channel_data
