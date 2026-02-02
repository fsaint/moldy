"""Integration tests for message routing."""

import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


@pytest.mark.asyncio
async def test_message_queue_send_message():
    """Test sending a message through the queue."""
    from moldy.services.message_queue import MessageQueue

    queue = MessageQueue()

    with patch.object(queue, "get_redis") as mock_get_redis:
        mock_redis = AsyncMock()
        mock_get_redis.return_value = mock_redis

        # Mock the response waiting
        mock_redis.xread.return_value = []

        with patch("moldy.services.message_queue.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock()

            result = await queue.send_message(
                agent_id="agent-123",
                text="Hello, agent!",
                metadata={"source": "test"},
            )

            # Verify message was added to stream
            mock_redis.xadd.assert_called()
            call_args = mock_redis.xadd.call_args
            assert "moldy:agent:agent-123:messages" in call_args[0]

            # Verify result structure
            assert "id" in result
            assert result["agent_id"] == "agent-123"


@pytest.mark.asyncio
async def test_message_queue_publish_response():
    """Test publishing a response from an agent."""
    from moldy.services.message_queue import MessageQueue

    queue = MessageQueue()

    with patch.object(queue, "get_redis") as mock_get_redis:
        mock_redis = AsyncMock()
        mock_get_redis.return_value = mock_redis

        with patch("moldy.services.message_queue.get_db_context") as mock_db:
            mock_session = AsyncMock()
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock()

            await queue.publish_response(
                agent_id="agent-123",
                request_id="msg-456",
                content="Hello, user!",
                tool_calls=[{"name": "browser", "result": {"title": "Test"}}],
            )

            # Verify response was added to stream
            mock_redis.xadd.assert_called()
            call_args = mock_redis.xadd.call_args
            assert "moldy:agent:agent-123:responses" in call_args[0]


@pytest.mark.asyncio
async def test_message_queue_get_pending():
    """Test getting pending messages."""
    from moldy.services.message_queue import MessageQueue

    queue = MessageQueue()

    with patch.object(queue, "get_redis") as mock_get_redis:
        mock_redis = AsyncMock()
        mock_get_redis.return_value = mock_redis

        # Mock pending messages
        mock_redis.xrange.return_value = [
            ("stream-id-1", {
                "id": "msg-1",
                "role": "user",
                "content": "Test message 1",
                "metadata": "{}",
            }),
            ("stream-id-2", {
                "id": "msg-2",
                "role": "user",
                "content": "Test message 2",
                "metadata": "{}",
            }),
        ]

        messages = await queue.get_pending_messages("agent-123", count=10)

        assert len(messages) == 2
        assert messages[0]["content"] == "Test message 1"
        assert messages[1]["content"] == "Test message 2"


@pytest.mark.asyncio
async def test_message_queue_dead_letter():
    """Test moving failed messages to dead letter queue."""
    from moldy.services.message_queue import MessageQueue

    queue = MessageQueue()

    with patch.object(queue, "get_redis") as mock_get_redis:
        mock_redis = AsyncMock()
        mock_get_redis.return_value = mock_redis

        # Mock the original message
        mock_redis.xrange.return_value = [
            ("stream-id-1", {
                "id": "msg-1",
                "content": "Failed message",
            }),
        ]

        await queue.move_to_dead_letter(
            agent_id="agent-123",
            stream_id="stream-id-1",
            error="Processing failed",
        )

        # Verify message was added to DLQ
        mock_redis.xadd.assert_called()
        call_args = mock_redis.xadd.call_args
        assert "dlq" in call_args[0][0]

        # Verify original was deleted
        mock_redis.xdel.assert_called()


@pytest.mark.asyncio
async def test_llm_client_anthropic():
    """Test LLM client with Anthropic."""
    import os

    with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}):
        with patch("anthropic.AsyncAnthropic") as mock_anthropic:
            from moldy.agent_runtime.llm_client import LLMClient

            # Setup mock response
            mock_client = AsyncMock()
            mock_anthropic.return_value = mock_client

            mock_response = MagicMock()
            mock_content_block = MagicMock()
            mock_content_block.type = "text"
            mock_content_block.text = "Hello, I'm Claude!"
            mock_response.content = [mock_content_block]
            mock_client.messages.create = AsyncMock(return_value=mock_response)

            client = LLMClient(model="claude-sonnet-4-20250514")
            result = await client.chat(
                messages=[{"role": "user", "content": "Hello"}],
                system="You are helpful",
            )

            assert result["content"] == "Hello, I'm Claude!"
            assert result["tool_calls"] == []


@pytest.mark.asyncio
async def test_tool_executor_unauthorized():
    """Test tool executor blocks unauthorized tools."""
    from moldy.agent_runtime.tool_executor import ToolExecutor

    executor = ToolExecutor(
        agent_id="agent-123",
        allowed_tools=["browser"],  # Only browser allowed
    )

    # Try to execute unauthorized tool
    result = await executor.execute("file_write", {"path": "/etc/passwd"})

    assert "error" in result
    assert "not authorized" in result["error"]


@pytest.mark.asyncio
async def test_tool_executor_allowed():
    """Test tool executor allows authorized tools."""
    from moldy.agent_runtime.tool_executor import ToolExecutor

    with patch("moldy.tools.browser.BrowserTool") as mock_browser:
        mock_browser_instance = AsyncMock()
        mock_browser_instance.description = "Browser tool"
        mock_browser_instance.parameters = {}
        mock_browser_instance.execute = AsyncMock(return_value={"title": "Test Page"})
        mock_browser.return_value = mock_browser_instance

        executor = ToolExecutor(
            agent_id="agent-123",
            allowed_tools=["browser"],
        )

        result = await executor.execute("browser", {"url": "https://example.com"})

        # Should succeed (mock returns result)
        mock_browser_instance.execute.assert_called_once()
