"""Kill switch - emergency agent termination."""

import logging
from typing import Any

from moldy.core.config import settings
from moldy.db.models import AgentStatus
from moldy.db.session import get_db_context
from sqlalchemy import select

logger = logging.getLogger("moldy.security_agent.kill_switch")


class KillSwitch:
    """Emergency agent termination handler."""

    async def kill_agent(self, agent_id: str, reason: str) -> bool:
        """Emergency kill an agent immediately.

        This is a nuclear option - immediately terminates the agent container.
        """
        logger.critical(f"KILL SWITCH ACTIVATED for agent {agent_id}: {reason}")

        try:
            # Import here to avoid circular imports
            from moldy.services.docker_runtime import DockerRuntime

            # Get agent from database
            async with get_db_context() as session:
                from moldy.db.models import Agent

                result = await session.execute(select(Agent).where(Agent.id == agent_id))
                agent = result.scalar_one_or_none()

                if not agent:
                    # Try by name
                    result = await session.execute(select(Agent).where(Agent.name == agent_id))
                    agent = result.scalar_one_or_none()

                if not agent:
                    logger.error(f"Agent {agent_id} not found for kill switch")
                    return False

                # Kill container if running
                if agent.container_id:
                    runtime = DockerRuntime()
                    try:
                        await runtime.kill_container(agent.container_id)
                        logger.info(f"Container {agent.container_id} killed")
                    except Exception as e:
                        logger.error(f"Failed to kill container: {e}")

                # Update agent status
                agent.status = AgentStatus.TERMINATED.value
                agent.container_id = None
                agent.error_message = f"TERMINATED: {reason}"

            # Log the kill
            from moldy.security_agent.audit import AuditLogger

            audit = AuditLogger()
            await audit.initialize()
            await audit.log(
                level="violation",
                event="agent_killed",
                agent_id=agent_id,
                details={
                    "reason": reason,
                    "action": "kill",
                },
            )

            logger.warning(f"Agent {agent_id} has been terminated: {reason}")
            return True

        except Exception as e:
            logger.error(f"Kill switch failed for agent {agent_id}: {e}")
            return False

    async def pause_agent(self, agent_id: str, reason: str) -> bool:
        """Pause an agent by stopping its container.

        Less severe than kill - allows for investigation and possible resume.
        """
        logger.warning(f"PAUSING agent {agent_id}: {reason}")

        try:
            from moldy.services.docker_runtime import DockerRuntime

            async with get_db_context() as session:
                from moldy.db.models import Agent

                result = await session.execute(select(Agent).where(Agent.id == agent_id))
                agent = result.scalar_one_or_none()

                if not agent:
                    result = await session.execute(select(Agent).where(Agent.name == agent_id))
                    agent = result.scalar_one_or_none()

                if not agent:
                    logger.error(f"Agent {agent_id} not found for pause")
                    return False

                # Stop container gracefully
                if agent.container_id:
                    runtime = DockerRuntime()
                    try:
                        await runtime.stop_container(agent.container_id, timeout=5)
                        logger.info(f"Container {agent.container_id} stopped")
                    except Exception as e:
                        logger.error(f"Failed to stop container: {e}")

                # Update status
                agent.status = AgentStatus.STOPPED.value
                agent.error_message = f"PAUSED: {reason}"

            # Log the pause
            from moldy.security_agent.audit import AuditLogger

            audit = AuditLogger()
            await audit.initialize()
            await audit.log(
                level="warning",
                event="agent_paused",
                agent_id=agent_id,
                details={
                    "reason": reason,
                    "action": "pause",
                },
            )

            logger.info(f"Agent {agent_id} has been paused: {reason}")
            return True

        except Exception as e:
            logger.error(f"Pause failed for agent {agent_id}: {e}")
            return False

    async def kill_all_agents(self, reason: str) -> dict[str, Any]:
        """Emergency kill ALL running agents.

        This is the most extreme option - use only in critical situations.
        """
        logger.critical(f"KILLING ALL AGENTS: {reason}")

        results = {"killed": [], "failed": []}

        try:
            from moldy.services.docker_runtime import DockerRuntime

            runtime = DockerRuntime()
            containers = await runtime.list_agent_containers()

            for container in containers:
                agent_id = container.get("agent_id")
                if container["status"] == "running":
                    success = await self.kill_agent(agent_id, reason)
                    if success:
                        results["killed"].append(agent_id)
                    else:
                        results["failed"].append(agent_id)

            # Log the mass kill
            from moldy.security_agent.audit import AuditLogger

            audit = AuditLogger()
            await audit.initialize()
            await audit.log(
                level="violation",
                event="all_agents_killed",
                details={
                    "reason": reason,
                    "killed_count": len(results["killed"]),
                    "failed_count": len(results["failed"]),
                },
            )

        except Exception as e:
            logger.error(f"Mass kill failed: {e}")

        return results

    async def block_tool_call(
        self,
        agent_id: str,
        tool_name: str,
        reason: str,
    ) -> dict[str, Any]:
        """Block a specific tool call and log it.

        Returns information about the blocked call.
        """
        logger.warning(f"BLOCKING tool call {tool_name} for agent {agent_id}: {reason}")

        from moldy.security_agent.audit import AuditLogger

        audit = AuditLogger()
        await audit.initialize()
        await audit.log(
            level="blocked",
            event="tool_call_blocked",
            agent_id=agent_id,
            details={
                "tool_name": tool_name,
                "reason": reason,
            },
        )

        return {
            "blocked": True,
            "agent_id": agent_id,
            "tool_name": tool_name,
            "reason": reason,
        }
