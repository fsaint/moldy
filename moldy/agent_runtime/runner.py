"""Agent runtime runner - main loop inside agent containers."""

import asyncio
import json
import logging
import os
import signal
import sys
from typing import Any

import redis.asyncio as redis

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("moldy.agent_runtime")


class AgentRuntime:
    """Runtime environment for an agent inside a container."""

    def __init__(self):
        self.agent_id = os.environ.get("AGENT_ID", "unknown")
        self.agent_name = os.environ.get("AGENT_NAME", "unknown")
        self.agent_role = os.environ.get("AGENT_ROLE", "")
        self.allowed_tools = os.environ.get("AGENT_TOOLS", "").split(",")
        self.model = os.environ.get("AGENT_MODEL", "claude-sonnet-4-20250514")
        self.redis_url = os.environ.get("REDIS_URL", "redis://localhost:6379")

        self._running = False
        self._redis: redis.Redis | None = None
        self._llm_client = None
        self._tool_executor = None

    async def start(self) -> None:
        """Start the agent runtime."""
        logger.info(f"Starting agent runtime for {self.agent_name} ({self.agent_id})")
        logger.info(f"Role: {self.agent_role}")
        logger.info(f"Allowed tools: {self.allowed_tools}")
        logger.info(f"Model: {self.model}")

        # Initialize Redis connection
        self._redis = redis.from_url(self.redis_url, decode_responses=True)

        # Initialize LLM client
        from moldy.agent_runtime.llm_client import LLMClient

        self._llm_client = LLMClient(model=self.model)

        # Initialize tool executor
        from moldy.agent_runtime.tool_executor import ToolExecutor

        self._tool_executor = ToolExecutor(
            agent_id=self.agent_id,
            allowed_tools=self.allowed_tools,
        )

        self._running = True

        # Announce that we're ready
        await self._publish_status("ready")

        # Start the main loop
        await self._main_loop()

    async def stop(self) -> None:
        """Stop the agent runtime."""
        logger.info(f"Stopping agent runtime for {self.agent_name}")
        self._running = False

        await self._publish_status("stopped")

        if self._redis:
            await self._redis.close()

    async def _main_loop(self) -> None:
        """Main message processing loop."""
        stream_name = f"moldy:agent:{self.agent_id}:messages"
        consumer_group = f"agent-{self.agent_id}"
        consumer_name = f"runtime-{self.agent_id}"

        # Create consumer group if it doesn't exist
        try:
            await self._redis.xgroup_create(stream_name, consumer_group, id="0", mkstream=True)
        except redis.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                raise

        logger.info(f"Listening for messages on {stream_name}")

        while self._running:
            try:
                # Read messages from stream
                messages = await self._redis.xreadgroup(
                    consumer_group,
                    consumer_name,
                    {stream_name: ">"},
                    count=1,
                    block=1000,  # 1 second timeout
                )

                for stream, stream_messages in messages:
                    for msg_id, data in stream_messages:
                        await self._process_message(msg_id, data)
                        # Acknowledge the message
                        await self._redis.xack(stream_name, consumer_group, msg_id)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in main loop: {e}")
                await asyncio.sleep(1)

    async def _process_message(self, msg_id: str, data: dict[str, str]) -> None:
        """Process a single message."""
        message_id = data.get("id", msg_id)
        content = data.get("content", "")
        metadata = json.loads(data.get("metadata", "{}"))

        logger.info(f"Processing message {message_id}: {content[:50]}...")

        try:
            # Build conversation context
            conversation = await self._build_conversation(content)

            # Call LLM
            response = await self._llm_client.chat(
                messages=conversation,
                system=self._build_system_prompt(),
                tools=self._get_tool_definitions(),
            )

            # Process tool calls if any
            tool_calls = []
            if response.get("tool_calls"):
                for tool_call in response["tool_calls"]:
                    result = await self._execute_tool(tool_call)
                    tool_calls.append({
                        "name": tool_call["name"],
                        "result": result,
                    })

            # Send response
            await self._send_response(
                message_id,
                response.get("content", ""),
                tool_calls,
            )

        except Exception as e:
            logger.error(f"Error processing message: {e}")
            await self._send_response(
                message_id,
                f"Error processing request: {e}",
                [],
            )

    def _build_system_prompt(self) -> str:
        """Build the system prompt for the agent."""
        return f"""You are an AI agent named {self.agent_name}.

Your role: {self.agent_role}

You have access to the following tools: {', '.join(self.allowed_tools) or 'None'}

Guidelines:
- Be helpful and complete tasks as requested
- Use tools when necessary to accomplish tasks
- Be concise but thorough in your responses
- If you cannot complete a task, explain why
- Always respect security boundaries - do not attempt to access unauthorized resources
"""

    async def _build_conversation(self, content: str) -> list[dict[str, str]]:
        """Build conversation history for the LLM."""
        # For MVP, just return the current message
        # In production, would fetch history from Redis/database
        return [{"role": "user", "content": content}]

    def _get_tool_definitions(self) -> list[dict[str, Any]]:
        """Get tool definitions for allowed tools."""
        return self._tool_executor.get_tool_definitions() if self._tool_executor else []

    async def _execute_tool(self, tool_call: dict[str, Any]) -> dict[str, Any]:
        """Execute a tool call."""
        tool_name = tool_call.get("name")
        tool_input = tool_call.get("input", {})

        # Notify security agent about tool call
        await self._redis.xadd(
            f"moldy:agent:{self.agent_id}:tool_calls",
            {
                "tool_name": tool_name,
                "input_data": json.dumps(tool_input),
            },
        )

        # Execute the tool
        if self._tool_executor:
            return await self._tool_executor.execute(tool_name, tool_input)
        else:
            return {"error": "Tool executor not initialized"}

    async def _send_response(
        self,
        request_id: str,
        content: str,
        tool_calls: list[dict[str, Any]],
    ) -> None:
        """Send response back through Redis."""
        response_stream = f"moldy:agent:{self.agent_id}:responses"

        await self._redis.xadd(
            response_stream,
            {
                "request_id": request_id,
                "content": content,
                "tool_calls": json.dumps(tool_calls),
                "metadata": json.dumps({}),
            },
        )

        logger.info(f"Sent response for {request_id}")

    async def _publish_status(self, status: str) -> None:
        """Publish agent status update."""
        await self._redis.publish(
            "moldy:agent:status",
            json.dumps({
                "agent_id": self.agent_id,
                "agent_name": self.agent_name,
                "status": status,
            }),
        )


def setup_signal_handlers(runtime: AgentRuntime) -> None:
    """Setup signal handlers for graceful shutdown."""

    def signal_handler(sig, frame):
        logger.info(f"Received signal {sig}, shutting down...")
        asyncio.create_task(runtime.stop())

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)


async def main() -> None:
    """Main entry point for the agent runtime."""
    runtime = AgentRuntime()
    setup_signal_handlers(runtime)

    try:
        await runtime.start()
    except KeyboardInterrupt:
        await runtime.stop()
    except Exception as e:
        logger.error(f"Agent runtime error: {e}")
        await runtime.stop()
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
