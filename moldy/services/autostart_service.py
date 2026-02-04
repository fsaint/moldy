"""Autostart service - handles startup initialization and auto-starting agents."""

import asyncio
import logging

from moldy.core.exceptions import AgentAlreadyExistsError
from moldy.services.agent_registry import AgentRegistry
from moldy.services.channel_service import ChannelService

logger = logging.getLogger(__name__)

# Default HR agent configuration
HR_AGENT_CONFIG = {
    "name": "hr",
    "role": """You are the HR (Human Resources) agent for the Moldy system. Your primary responsibility is to manage the team of AI agents.

Your capabilities:
- Create new agents with specific roles and capabilities
- Configure agent tools, models, and settings
- Start and stop agents as needed
- Monitor agent status and health
- Delete agents that are no longer needed

When creating agents, consider:
- What role/purpose the agent should serve
- What tools the agent needs to accomplish its tasks
- Whether the agent should auto-start with the system
- Which channels the agent should belong to

Available tools you can assign to agents:
- browser: Web browsing capabilities
- agent_management: Ability to manage other agents (use sparingly)

Be helpful and proactive in building an effective team of agents to serve the user's needs.""",
    "tools": ["agent_management"],
    "auto_start": True,
    "channels": ["general"],
}


async def initialize_defaults() -> None:
    """Initialize default resources on startup.

    Creates the default 'general' channel and HR agent if they don't exist.
    """
    try:
        # Create default channel
        channel_service = ChannelService()
        await channel_service.ensure_default_channel()
        logger.info("Default channel initialized")

        # Create HR agent
        await _ensure_hr_agent()

        # Send system started notification
        await _send_startup_notification()
    except Exception as e:
        logger.error(f"Failed to initialize defaults: {e}")


async def _send_startup_notification() -> None:
    """Send Telegram notification that the system has started."""
    try:
        from moldy.services.notification_service import get_notification_service
        notifier = get_notification_service()
        await notifier.notify_system_started()
    except Exception as e:
        logger.debug(f"Failed to send startup notification: {e}")


async def _ensure_hr_agent() -> None:
    """Create the HR agent if it doesn't exist."""
    try:
        registry = AgentRegistry()

        # Check if HR agent already exists
        try:
            await registry.get_agent(HR_AGENT_CONFIG["name"])
            logger.info("HR agent already exists")
            return
        except Exception:
            pass  # Agent doesn't exist, create it

        # Create HR agent
        await registry.create_agent(
            name=HR_AGENT_CONFIG["name"],
            role=HR_AGENT_CONFIG["role"],
            tools=HR_AGENT_CONFIG["tools"],
            auto_start=HR_AGENT_CONFIG["auto_start"],
            channels=HR_AGENT_CONFIG["channels"],
        )
        logger.info("HR agent created successfully")

    except AgentAlreadyExistsError:
        logger.info("HR agent already exists")
    except Exception as e:
        logger.error(f"Failed to create HR agent: {e}")


async def start_autostart_agents() -> None:
    """Start all agents marked with auto_start=True.

    Called during application startup to automatically start
    agents that should be running when the system comes up.
    """
    try:
        registry = AgentRegistry()
        agents = await registry.get_autostart_agents()

        if not agents:
            logger.info("No auto-start agents configured")
            return

        logger.info(f"Starting {len(agents)} auto-start agents")

        # Start agents concurrently but with some delay between them
        # to avoid overwhelming the system
        for agent in agents:
            try:
                logger.info(f"Auto-starting agent: {agent.name}")
                await registry.start_agent(agent.id)
                # Small delay between starts to avoid resource contention
                await asyncio.sleep(0.5)
            except Exception as e:
                logger.error(f"Failed to auto-start agent {agent.name}: {e}")

        logger.info("Auto-start agents initialization complete")

    except Exception as e:
        logger.error(f"Failed to start auto-start agents: {e}")
