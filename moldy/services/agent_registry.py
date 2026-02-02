"""Agent registry service - manages agent lifecycle."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from moldy.core.config import settings
from moldy.core.exceptions import (
    AgentAlreadyExistsError,
    AgentNotFoundError,
    AgentStateError,
)
from moldy.db.models import Agent, AgentStatus, Message
from moldy.db.session import get_db_context


class AgentRegistry:
    """Service for managing agents."""

    async def create_agent(
        self,
        name: str,
        role: str,
        tools: list[str] | None = None,
        model: str | None = None,
        config: dict[str, Any] | None = None,
    ) -> Agent:
        """Create a new agent."""
        async with get_db_context() as session:
            agent = Agent(
                name=name,
                role=role,
                status=AgentStatus.CREATED.value,
                tools=tools or [],
                model=model or settings.default_model,
                config=config or {},
            )

            try:
                session.add(agent)
                await session.flush()
                await session.refresh(agent)
                return agent
            except IntegrityError:
                raise AgentAlreadyExistsError(name)

    async def get_agent(self, agent_id: str) -> Agent:
        """Get agent by ID or name."""
        async with get_db_context() as session:
            # Try by ID first
            result = await session.execute(select(Agent).where(Agent.id == agent_id))
            agent = result.scalar_one_or_none()

            if not agent:
                # Try by name
                result = await session.execute(select(Agent).where(Agent.name == agent_id))
                agent = result.scalar_one_or_none()

            if not agent:
                raise AgentNotFoundError(agent_id)

            return agent

    async def list_agents(self, status: str | None = None) -> list[Agent]:
        """List all agents, optionally filtered by status."""
        async with get_db_context() as session:
            query = select(Agent).order_by(Agent.created_at.desc())

            if status:
                query = query.where(Agent.status == status)

            result = await session.execute(query)
            return list(result.scalars().all())

    async def update_agent(
        self,
        agent_id: str,
        role: str | None = None,
        tools: list[str] | None = None,
        model: str | None = None,
        config: dict[str, Any] | None = None,
    ) -> Agent:
        """Update an agent."""
        async with get_db_context() as session:
            agent = await self._get_agent_in_session(session, agent_id)

            if role is not None:
                agent.role = role
            if tools is not None:
                agent.tools = tools
            if model is not None:
                agent.model = model
            if config is not None:
                agent.config = {**agent.config, **config}

            await session.flush()
            await session.refresh(agent)
            return agent

    async def delete_agent(self, agent_id: str) -> None:
        """Delete an agent."""
        async with get_db_context() as session:
            agent = await self._get_agent_in_session(session, agent_id)

            # Stop container if running
            if agent.status == AgentStatus.ACTIVE.value and agent.container_id:
                from moldy.services.docker_runtime import DockerRuntime

                runtime = DockerRuntime()
                await runtime.stop_container(agent.container_id)

            await session.delete(agent)

    async def start_agent(self, agent_id: str) -> Agent:
        """Start an agent's container."""
        async with get_db_context() as session:
            agent = await self._get_agent_in_session(session, agent_id)

            if agent.status == AgentStatus.ACTIVE.value:
                raise AgentStateError(agent_id, agent.status, "start")

            # Update status to starting
            agent.status = AgentStatus.STARTING.value
            await session.flush()

            try:
                # Create and start container
                from moldy.services.docker_runtime import DockerRuntime

                runtime = DockerRuntime()
                container_id = await runtime.create_agent_container(agent)

                # Update agent with container info
                agent.container_id = container_id
                agent.status = AgentStatus.ACTIVE.value
                agent.error_message = None

                await session.flush()
                await session.refresh(agent)
                return agent

            except Exception as e:
                agent.status = AgentStatus.ERROR.value
                agent.error_message = str(e)
                await session.flush()
                raise

    async def stop_agent(self, agent_id: str) -> Agent:
        """Stop an agent's container."""
        async with get_db_context() as session:
            agent = await self._get_agent_in_session(session, agent_id)

            if agent.status != AgentStatus.ACTIVE.value:
                raise AgentStateError(agent_id, agent.status, "stop")

            agent.status = AgentStatus.STOPPING.value
            await session.flush()

            try:
                if agent.container_id:
                    from moldy.services.docker_runtime import DockerRuntime

                    runtime = DockerRuntime()
                    await runtime.stop_container(agent.container_id)

                agent.status = AgentStatus.STOPPED.value
                agent.container_id = None

                await session.flush()
                await session.refresh(agent)
                return agent

            except Exception as e:
                agent.status = AgentStatus.ERROR.value
                agent.error_message = str(e)
                await session.flush()
                raise

    async def restart_agent(self, agent_id: str) -> Agent:
        """Restart an agent's container."""
        agent = await self.get_agent(agent_id)

        if agent.status == AgentStatus.ACTIVE.value:
            await self.stop_agent(agent_id)

        return await self.start_agent(agent_id)

    async def kill_agent(self, agent_id: str) -> Agent:
        """Emergency kill an agent."""
        async with get_db_context() as session:
            agent = await self._get_agent_in_session(session, agent_id)

            if agent.container_id:
                from moldy.services.docker_runtime import DockerRuntime

                runtime = DockerRuntime()
                await runtime.kill_container(agent.container_id)

            agent.status = AgentStatus.TERMINATED.value
            agent.container_id = None

            # Log the kill action
            from moldy.services.security_service import SecurityService

            security = SecurityService()
            await security.log_event(
                level="violation",
                event="agent_killed",
                agent_id=agent.id,
                details={"reason": "emergency_kill"},
            )

            await session.flush()
            await session.refresh(agent)
            return agent

    async def get_agent_messages(
        self,
        agent_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Get message history for an agent."""
        async with get_db_context() as session:
            result = await session.execute(
                select(Message)
                .where(Message.agent_id == agent_id)
                .order_by(Message.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            messages = result.scalars().all()

            return [
                {
                    "id": msg.id,
                    "role": msg.role,
                    "content": msg.content,
                    "metadata": msg.metadata,
                    "created_at": msg.created_at.isoformat() if msg.created_at else None,
                }
                for msg in messages
            ]

    async def _get_agent_in_session(self, session, agent_id: str) -> Agent:
        """Get agent within an existing session."""
        result = await session.execute(select(Agent).where(Agent.id == agent_id))
        agent = result.scalar_one_or_none()

        if not agent:
            result = await session.execute(select(Agent).where(Agent.name == agent_id))
            agent = result.scalar_one_or_none()

        if not agent:
            raise AgentNotFoundError(agent_id)

        return agent
