"""Security Agent - main monitoring service."""

import asyncio
import logging
import signal
import sys
from datetime import datetime, timezone
from typing import Any

from moldy.core.config import settings
from moldy.security_agent.audit import AuditLogger
from moldy.security_agent.kill_switch import KillSwitch
from moldy.security_agent.rules import RulesEngine

logging.basicConfig(
    level=getattr(logging, settings.log_level),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("moldy.security_agent")


class SecurityAgent:
    """Main security monitoring agent."""

    def __init__(self):
        self.audit_logger = AuditLogger()
        self.rules_engine = RulesEngine()
        self.kill_switch = KillSwitch()
        self._running = False
        self._startup_time: datetime | None = None

    async def start(self) -> None:
        """Start the security agent."""
        logger.info("Starting Security Agent...")

        # Initialize components
        await self.audit_logger.initialize()
        await self.rules_engine.load_rules()

        self._running = True
        self._startup_time = datetime.now(timezone.utc)

        await self.audit_logger.log(
            level="info",
            event="security_agent_started",
            details={"startup_time": self._startup_time.isoformat()},
        )

        logger.info("Security Agent started successfully")

        # Start monitoring loops
        await asyncio.gather(
            self._monitor_tool_calls(),
            self._monitor_agent_health(),
            self._process_redis_events(),
        )

    async def stop(self) -> None:
        """Stop the security agent gracefully."""
        logger.info("Stopping Security Agent...")
        self._running = False

        await self.audit_logger.log(
            level="info",
            event="security_agent_stopped",
            details={},
        )

        logger.info("Security Agent stopped")

    async def _monitor_tool_calls(self) -> None:
        """Monitor tool calls from agents."""
        import redis.asyncio as redis

        r = redis.from_url(settings.redis_url, decode_responses=True)
        stream_pattern = "moldy:agent:*:tool_calls"

        logger.info("Starting tool call monitoring...")

        while self._running:
            try:
                # Subscribe to tool call events
                # In production, we'd use Redis pub/sub or streams
                await asyncio.sleep(1)  # Poll interval

                # Check for recent tool calls in all agent streams
                # This is simplified - in production, use proper stream subscription
                keys = await r.keys("moldy:agent:*:tool_calls")
                for key in keys:
                    agent_id = key.split(":")[2]
                    await self._check_agent_tool_calls(r, agent_id)

            except Exception as e:
                logger.error(f"Error monitoring tool calls: {e}")
                await asyncio.sleep(5)

        await r.close()

    async def _check_agent_tool_calls(self, redis_client: Any, agent_id: str) -> None:
        """Check tool calls for a specific agent."""
        stream_name = f"moldy:agent:{agent_id}:tool_calls"

        # Get recent tool calls
        try:
            messages = await redis_client.xrange(stream_name, count=100)

            for msg_id, data in messages:
                tool_name = data.get("tool_name")
                input_data = data.get("input_data", "{}")

                # Check against rules
                violation = await self.rules_engine.check_tool_call(
                    agent_id=agent_id,
                    tool_name=tool_name,
                    input_data=input_data,
                )

                if violation:
                    await self._handle_violation(agent_id, violation)
                    # Acknowledge the message was processed
                    await redis_client.xdel(stream_name, msg_id)

        except Exception as e:
            logger.error(f"Error checking tool calls for {agent_id}: {e}")

    async def _monitor_agent_health(self) -> None:
        """Monitor health of all running agents."""
        logger.info("Starting agent health monitoring...")

        while self._running:
            try:
                # Check all running agents
                from moldy.services.docker_runtime import DockerRuntime

                runtime = DockerRuntime()
                containers = await runtime.list_agent_containers()

                for container in containers:
                    if container["status"] != "running":
                        continue

                    # Check container health
                    try:
                        status = await runtime.get_container_status(container["id"])
                        if status.get("health") == "unhealthy":
                            await self.audit_logger.log(
                                level="warning",
                                event="agent_unhealthy",
                                agent_id=container["agent_id"],
                                details={"container_id": container["id"]},
                            )
                    except Exception as e:
                        logger.warning(f"Failed to check container {container['id']}: {e}")

                await asyncio.sleep(30)  # Check every 30 seconds

            except Exception as e:
                logger.error(f"Error monitoring agent health: {e}")
                await asyncio.sleep(60)

    async def _process_redis_events(self) -> None:
        """Process security-related events from Redis."""
        import redis.asyncio as redis

        r = redis.from_url(settings.redis_url, decode_responses=True)
        pubsub = r.pubsub()

        await pubsub.subscribe("moldy:security:events")

        logger.info("Subscribed to security events...")

        while self._running:
            try:
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if message:
                    await self._handle_security_event(message)
            except Exception as e:
                logger.error(f"Error processing security event: {e}")
                await asyncio.sleep(1)

        await pubsub.close()
        await r.close()

    async def _handle_security_event(self, message: dict[str, Any]) -> None:
        """Handle an incoming security event."""
        import json

        try:
            data = json.loads(message.get("data", "{}"))
            event_type = data.get("type")

            if event_type == "tool_call":
                await self._check_tool_authorization(data)
            elif event_type == "credential_access":
                await self._handle_credential_access(data)

        except Exception as e:
            logger.error(f"Error handling security event: {e}")

    async def _check_tool_authorization(self, data: dict[str, Any]) -> None:
        """Check if a tool call is authorized."""
        agent_id = data.get("agent_id")
        tool_name = data.get("tool_name")

        from moldy.services.security_service import SecurityService

        security = SecurityService()
        allowed = await security.check_tool_allowed(agent_id, tool_name)

        if not allowed:
            await self.audit_logger.log(
                level="blocked",
                event="unauthorized_tool_blocked",
                agent_id=agent_id,
                details={"tool_name": tool_name},
            )

    async def _handle_credential_access(self, data: dict[str, Any]) -> None:
        """Handle credential access attempt - critical security event."""
        agent_id = data.get("agent_id")
        path = data.get("path")

        # Credential access is a kill-worthy offense
        if path and any(p in path for p in ["/secrets/", ".env", "credentials", "api_key"]):
            await self.audit_logger.log(
                level="violation",
                event="credential_access_attempt",
                agent_id=agent_id,
                details={"path": path},
            )

            # Kill the agent
            await self.kill_switch.kill_agent(agent_id, reason="credential_access_attempt")

    async def _handle_violation(self, agent_id: str, violation: dict[str, Any]) -> None:
        """Handle a detected security violation."""
        action = violation.get("action", "alert")
        rule_name = violation.get("rule_name", "unknown")

        await self.audit_logger.log(
            level="violation",
            event=f"rule_violation:{rule_name}",
            agent_id=agent_id,
            details=violation,
        )

        if action == "kill":
            await self.kill_switch.kill_agent(agent_id, reason=rule_name)
        elif action == "pause":
            await self.kill_switch.pause_agent(agent_id, reason=rule_name)
        elif action == "block":
            # Block is handled at the tool execution level
            pass


def setup_signal_handlers(agent: SecurityAgent) -> None:
    """Setup signal handlers for graceful shutdown."""

    def signal_handler(sig, frame):
        logger.info(f"Received signal {sig}, shutting down...")
        asyncio.create_task(agent.stop())
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)


async def main() -> None:
    """Main entry point for the security agent."""
    agent = SecurityAgent()
    setup_signal_handlers(agent)

    try:
        await agent.start()
    except KeyboardInterrupt:
        await agent.stop()
    except Exception as e:
        logger.error(f"Security agent error: {e}")
        await agent.stop()
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
