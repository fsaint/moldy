#!/usr/bin/env python3
"""
Moldy Agent Bridge

Connects an agent to the Moldy orchestrator via Redis Streams,
using the Anthropic API for LLM responses.
"""

import asyncio
import json
import os
import signal
import sys
from datetime import datetime

import anthropic
import redis.asyncio as redis


# Configuration from environment
AGENT_ID = os.environ.get("AGENT_ID", "unknown")
AGENT_NAME = os.environ.get("AGENT_NAME", "unknown")
AGENT_ROLE = os.environ.get("AGENT_ROLE", "You are a helpful assistant.")
# Strip provider prefix if present (e.g., "anthropic/claude-sonnet-4-20250514" -> "claude-sonnet-4-20250514")
_raw_model = os.environ.get("AGENT_MODEL", "claude-sonnet-4-20250514")
AGENT_MODEL = _raw_model.split("/")[-1] if "/" in _raw_model else _raw_model
AGENT_TOOLS = os.environ.get("AGENT_TOOLS", "")
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")

# Redis stream names
MESSAGE_STREAM = f"moldy:agent:{AGENT_ID}:messages"
RESPONSE_STREAM = f"moldy:agent:{AGENT_ID}:responses"
TOOL_CALL_STREAM = f"moldy:agent:{AGENT_ID}:tool_calls"
CONSUMER_GROUP = f"agent-{AGENT_ID}"
CONSUMER_NAME = f"bridge-{AGENT_ID}"

# Build system prompt
SYSTEM_PROMPT = f"""You are an AI agent named {AGENT_NAME}.

Your role: {AGENT_ROLE}

Available tools: {AGENT_TOOLS}

Guidelines:
- Be helpful and complete tasks as requested
- Use tools when necessary to accomplish tasks
- Be concise but thorough in your responses
- If you cannot complete a task, explain why
- Always respect security boundaries
"""


class AgentBridge:
    def __init__(self):
        self.redis: redis.Redis | None = None
        self.client = anthropic.Anthropic()
        self.running = True
        self.conversation_history: list[dict] = []

    async def connect(self):
        """Connect to Redis."""
        print(f"[Bridge] Connecting to Redis: {REDIS_URL}")
        self.redis = redis.from_url(REDIS_URL, decode_responses=True)
        await self.redis.ping()
        print("[Bridge] Connected to Redis")

    async def init_consumer_group(self):
        """Initialize Redis consumer group."""
        try:
            await self.redis.xgroup_create(MESSAGE_STREAM, CONSUMER_GROUP, id="0", mkstream=True)
            print(f"[Bridge] Created consumer group {CONSUMER_GROUP}")
        except redis.ResponseError as e:
            if "BUSYGROUP" in str(e):
                print(f"[Bridge] Consumer group {CONSUMER_GROUP} already exists")
            else:
                raise

    async def publish_status(self, status: str):
        """Publish agent status."""
        await self.redis.publish(
            "moldy:agent:status",
            json.dumps({
                "agent_id": AGENT_ID,
                "agent_name": AGENT_NAME,
                "status": status,
                "timestamp": datetime.utcnow().isoformat(),
            }),
        )

    async def process_message(self, message_id: str, data: dict):
        """Process a message from the queue."""
        request_id = data.get("id", message_id)
        content = data.get("content", "")
        metadata = json.loads(data.get("metadata", "{}"))

        print(f"[Bridge] Processing message {request_id}: {content[:50]}...")

        try:
            # Add user message to history
            self.conversation_history.append({"role": "user", "content": content})

            # Call Anthropic API
            response = self.client.messages.create(
                model=AGENT_MODEL,
                max_tokens=4096,
                system=SYSTEM_PROMPT,
                messages=self.conversation_history,
            )

            # Extract response
            response_content = ""
            for block in response.content:
                if hasattr(block, "text"):
                    response_content += block.text

            # Add assistant response to history
            self.conversation_history.append({"role": "assistant", "content": response_content})

            # Keep history manageable (last 20 messages)
            if len(self.conversation_history) > 20:
                self.conversation_history = self.conversation_history[-20:]

            # Send response back
            await self.redis.xadd(
                RESPONSE_STREAM,
                {
                    "request_id": request_id,
                    "content": response_content,
                    "tool_calls": "[]",
                    "metadata": json.dumps({**metadata, "processed_at": datetime.utcnow().isoformat()}),
                },
            )

            print(f"[Bridge] Response sent for {request_id}")

        except Exception as e:
            print(f"[Bridge] Error processing message: {e}")

            # Send error response
            await self.redis.xadd(
                RESPONSE_STREAM,
                {
                    "request_id": request_id,
                    "content": f"Error: {e}",
                    "tool_calls": "[]",
                    "metadata": json.dumps({"error": True, "error_message": str(e)}),
                },
            )

    async def message_loop(self):
        """Main message processing loop."""
        print(f"[Bridge] Listening for messages on {MESSAGE_STREAM}...")

        while self.running:
            try:
                # Read from stream with blocking
                messages = await self.redis.xreadgroup(
                    CONSUMER_GROUP,
                    CONSUMER_NAME,
                    {MESSAGE_STREAM: ">"},
                    count=1,
                    block=5000,
                )

                if messages:
                    for stream, stream_messages in messages:
                        for message_id, data in stream_messages:
                            await self.process_message(message_id, data)
                            # Acknowledge message
                            await self.redis.xack(MESSAGE_STREAM, CONSUMER_GROUP, message_id)

            except Exception as e:
                print(f"[Bridge] Error in message loop: {e}")
                await asyncio.sleep(1)

    async def shutdown(self):
        """Graceful shutdown."""
        print("[Bridge] Shutting down...")
        self.running = False
        await self.publish_status("stopping")
        if self.redis:
            await self.redis.close()
        print("[Bridge] Shutdown complete")

    async def run(self):
        """Main entry point."""
        try:
            await self.connect()
            await self.init_consumer_group()
            await self.publish_status("ready")
            await self.message_loop()
        except Exception as e:
            print(f"[Bridge] Fatal error: {e}")
            await self.publish_status("error")
            sys.exit(1)


async def main():
    print("=== Moldy Agent Bridge ===")
    print(f"Agent ID: {AGENT_ID}")
    print(f"Agent Name: {AGENT_NAME}")
    print(f"Agent Role: {AGENT_ROLE[:50]}...")
    print(f"Model: {AGENT_MODEL}")

    bridge = AgentBridge()

    # Handle signals
    loop = asyncio.get_event_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, lambda: asyncio.create_task(bridge.shutdown()))

    await bridge.run()


if __name__ == "__main__":
    asyncio.run(main())
