#!/usr/bin/env python3
"""
Moldy-OpenClaw Bridge

Bridges Redis streams (Moldy orchestrator) to OpenClaw agent CLI.
Uses openclaw agent --local to run the agent without the Gateway.
"""

import asyncio
import json
import os
import signal
import subprocess
import sys
from datetime import datetime

import redis.asyncio as redis

# Configuration from environment
AGENT_ID = os.environ.get("AGENT_ID", "unknown")
AGENT_NAME = os.environ.get("AGENT_NAME", "unknown")
AGENT_ROLE = os.environ.get("AGENT_ROLE", "You are a helpful assistant.")
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")
THINKING_LEVEL = os.environ.get("OPENCLAW_THINKING", "medium")

# Redis stream names
MESSAGE_STREAM = f"moldy:agent:{AGENT_ID}:messages"
RESPONSE_STREAM = f"moldy:agent:{AGENT_ID}:responses"
TOOL_CALL_STREAM = f"moldy:agent:{AGENT_ID}:tool_calls"
CONSUMER_GROUP = f"agent-{AGENT_ID}"
CONSUMER_NAME = f"bridge-{AGENT_ID}"


class OpenClawBridge:
    def __init__(self):
        self.redis: redis.Redis | None = None
        self.running = True
        self.session_id = AGENT_ID  # Use agent ID as session ID for continuity

    async def connect_redis(self):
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
        """Publish agent status to Redis."""
        await self.redis.publish(
            "moldy:agent:status",
            json.dumps({
                "agent_id": AGENT_ID,
                "agent_name": AGENT_NAME,
                "status": status,
                "timestamp": datetime.utcnow().isoformat(),
            }),
        )

    def run_openclaw_agent(self, message: str) -> dict:
        """Run openclaw agent command and get response."""
        cmd = [
            "openclaw", "agent",
            "--local",
            "--message", message,
            "--session-id", self.session_id,
            "--thinking", THINKING_LEVEL,
            "--json",
            "--timeout", "300",
        ]

        print(f"[Bridge] Running: {' '.join(cmd[:6])}...")

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=330,  # Slightly more than the agent timeout
                env={
                    **os.environ,
                    # Ensure the system prompt is set
                    "OPENCLAW_SYSTEM_PROMPT": f"Your name is {AGENT_NAME}.\n\n{AGENT_ROLE}",
                }
            )

            if result.returncode != 0:
                print(f"[Bridge] OpenClaw error (code {result.returncode}): {result.stderr}")
                return {
                    "content": f"Error: {result.stderr or 'Unknown error'}",
                    "tool_calls": [],
                }

            # Try to parse JSON response
            try:
                response = json.loads(result.stdout)

                # OpenClaw returns: {"payloads": [{"text": "...", "mediaUrl": null}], "meta": {...}}
                if "payloads" in response and response["payloads"]:
                    text_parts = []
                    for payload in response["payloads"]:
                        if payload.get("text"):
                            text_parts.append(payload["text"])
                    content = "\n".join(text_parts) if text_parts else str(response)
                else:
                    # Fallback for other response formats
                    content = response.get("content", response.get("message", response.get("text", str(response))))

                return {
                    "content": content,
                    "tool_calls": response.get("tool_calls", response.get("toolCalls", [])),
                }
            except json.JSONDecodeError:
                # Return raw output if not JSON
                return {
                    "content": result.stdout.strip() or result.stderr.strip() or "No response",
                    "tool_calls": [],
                }

        except subprocess.TimeoutExpired:
            return {
                "content": "Error: Agent response timed out",
                "tool_calls": [],
            }
        except Exception as e:
            return {
                "content": f"Error: {str(e)}",
                "tool_calls": [],
            }

    async def process_message(self, message_id: str, data: dict):
        """Process a message from Redis and send to OpenClaw."""
        request_id = data.get("id", message_id)
        content = data.get("content", "")
        metadata = json.loads(data.get("metadata", "{}"))

        print(f"[Bridge] Processing message {request_id}: {content[:50]}...")

        try:
            # Run OpenClaw agent (in thread pool to avoid blocking)
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(None, self.run_openclaw_agent, content)

            response_content = result.get("content", "")
            tool_calls = result.get("tool_calls", [])

            # Log tool calls
            for tool_call in tool_calls:
                await self.redis.xadd(
                    TOOL_CALL_STREAM,
                    {
                        "tool_name": tool_call.get("name", tool_call.get("tool", "unknown")),
                        "input_data": json.dumps(tool_call.get("input", tool_call.get("arguments", {}))),
                        "timestamp": datetime.utcnow().isoformat(),
                    },
                )

            # Send response back via Redis
            await self.redis.xadd(
                RESPONSE_STREAM,
                {
                    "request_id": request_id,
                    "content": response_content,
                    "tool_calls": json.dumps(tool_calls),
                    "metadata": json.dumps({**metadata, "processed_at": datetime.utcnow().isoformat()}),
                },
            )

            print(f"[Bridge] Response sent for {request_id}")

        except Exception as e:
            print(f"[Bridge] Error processing message: {e}")
            import traceback
            traceback.print_exc()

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
                # Read from Redis stream with blocking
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
            await self.connect_redis()
            await self.init_consumer_group()
            await self.publish_status("ready")
            await self.message_loop()
        except Exception as e:
            print(f"[Bridge] Fatal error: {e}")
            import traceback
            traceback.print_exc()
            await self.publish_status("error")
            sys.exit(1)


async def main():
    print("=== Moldy-OpenClaw Bridge ===")
    print(f"Agent ID: {AGENT_ID}")
    print(f"Agent Name: {AGENT_NAME}")
    print(f"Agent Role: {AGENT_ROLE[:50]}...")
    print(f"Using: openclaw agent --local")

    bridge = OpenClawBridge()

    # Handle signals
    loop = asyncio.get_event_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, lambda: asyncio.create_task(bridge.shutdown()))

    await bridge.run()


if __name__ == "__main__":
    asyncio.run(main())
