"""Message queue service using Redis Streams."""

import json
import uuid
from typing import Any

import redis.asyncio as redis

from moldy.core.config import settings
from moldy.db.models import Message
from moldy.db.session import get_db_context


class MessageQueue:
    """Message queue service using Redis Streams."""

    def __init__(self):
        self._redis: redis.Redis | None = None

    async def get_redis(self) -> redis.Redis:
        """Get Redis connection."""
        if self._redis is None:
            self._redis = redis.from_url(settings.redis_url, decode_responses=True)
        return self._redis

    async def close(self) -> None:
        """Close Redis connection."""
        if self._redis:
            await self._redis.close()
            self._redis = None

    def _get_stream_name(self, agent_id: str) -> str:
        """Get stream name for an agent."""
        return f"moldy:agent:{agent_id}:messages"

    def _get_response_stream(self, agent_id: str) -> str:
        """Get response stream name for an agent."""
        return f"moldy:agent:{agent_id}:responses"

    async def send_message(
        self,
        agent_id: str,
        text: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Send a message to an agent."""
        message_id = str(uuid.uuid4())
        r = await self.get_redis()

        # Store message in database
        async with get_db_context() as session:
            db_message = Message(
                id=message_id,
                agent_id=agent_id,
                role="user",
                content=text,
                metadata=metadata or {},
            )
            session.add(db_message)

        # Publish to Redis stream
        stream_name = self._get_stream_name(agent_id)
        await r.xadd(
            stream_name,
            {
                "id": message_id,
                "role": "user",
                "content": text,
                "metadata": json.dumps(metadata or {}),
            },
        )

        # Wait for response (with timeout)
        response = await self._wait_for_response(agent_id, message_id)

        return {
            "id": message_id,
            "agent_id": agent_id,
            "response": response.get("content", ""),
            "tool_calls": response.get("tool_calls", []),
            "metadata": response.get("metadata", {}),
        }

    async def _wait_for_response(
        self,
        agent_id: str,
        message_id: str,
        timeout: float = 120.0,  # OpenClaw can take a while
    ) -> dict[str, Any]:
        """Wait for a response from the agent."""
        import time
        r = await self.get_redis()
        response_stream = self._get_response_stream(agent_id)

        # Track the last ID we've seen to only get new messages
        last_id = "$"  # "$" means only new messages from now on

        # Poll for response
        start_time = time.time()
        while (time.time() - start_time) < timeout:
            messages = await r.xread(
                {response_stream: last_id},
                count=10,
                block=1000,  # Block for 1 second
            )

            for stream, stream_messages in messages:
                for msg_id, data in stream_messages:
                    last_id = msg_id  # Update last seen ID

                    if data.get("request_id") == message_id:
                        # Found our response - delete from stream
                        await r.xdel(response_stream, msg_id)

                        content = data.get("content", "")
                        tool_calls = json.loads(data.get("tool_calls", "[]"))
                        metadata = json.loads(data.get("metadata", "{}"))

                        # Save assistant response to database
                        async with get_db_context() as session:
                            db_message = Message(
                                agent_id=agent_id,
                                role="assistant",
                                content=content,
                                message_metadata={
                                    "request_id": message_id,
                                    "tool_calls": tool_calls,
                                    **metadata,
                                },
                            )
                            session.add(db_message)

                        return {
                            "content": content,
                            "tool_calls": tool_calls,
                            "metadata": metadata,
                        }

        # Timeout - return placeholder response
        return {
            "content": "Agent is processing your request...",
            "tool_calls": [],
            "metadata": {"status": "pending"},
        }

    async def get_pending_messages(
        self,
        agent_id: str,
        count: int = 10,
    ) -> list[dict[str, Any]]:
        """Get pending messages for an agent."""
        r = await self.get_redis()
        stream_name = self._get_stream_name(agent_id)

        messages = await r.xrange(stream_name, count=count)

        return [
            {
                "stream_id": msg_id,
                "id": data.get("id"),
                "role": data.get("role"),
                "content": data.get("content"),
                "metadata": json.loads(data.get("metadata", "{}")),
            }
            for msg_id, data in messages
        ]

    async def publish_response(
        self,
        agent_id: str,
        request_id: str,
        content: str,
        tool_calls: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Publish a response from an agent."""
        r = await self.get_redis()
        response_stream = self._get_response_stream(agent_id)

        # Store response in database
        async with get_db_context() as session:
            db_message = Message(
                agent_id=agent_id,
                role="assistant",
                content=content,
                metadata={
                    "request_id": request_id,
                    "tool_calls": tool_calls or [],
                    **(metadata or {}),
                },
            )
            session.add(db_message)

        # Publish to response stream
        await r.xadd(
            response_stream,
            {
                "request_id": request_id,
                "content": content,
                "tool_calls": json.dumps(tool_calls or []),
                "metadata": json.dumps(metadata or {}),
            },
        )

    async def acknowledge_message(self, agent_id: str, stream_id: str) -> None:
        """Acknowledge a message has been processed."""
        r = await self.get_redis()
        stream_name = self._get_stream_name(agent_id)
        await r.xdel(stream_name, stream_id)

    async def move_to_dead_letter(
        self,
        agent_id: str,
        stream_id: str,
        error: str,
    ) -> None:
        """Move a failed message to the dead letter queue."""
        r = await self.get_redis()
        stream_name = self._get_stream_name(agent_id)
        dlq_name = f"moldy:agent:{agent_id}:dlq"

        # Get the message
        messages = await r.xrange(stream_name, min=stream_id, max=stream_id, count=1)

        if messages:
            msg_id, data = messages[0]
            # Add to DLQ with error info
            data["error"] = error
            data["original_stream_id"] = msg_id
            await r.xadd(dlq_name, data)
            # Remove from original stream
            await r.xdel(stream_name, msg_id)
