"""Database model tests."""

import pytest

from moldy.db.models import Agent, AgentStatus, AuditLog, Channel, Message, SecurityRule, ToolCall


def test_agent_model():
    """Test Agent model creation."""
    agent = Agent(
        name="test-agent",
        role="Test role",
        status=AgentStatus.CREATED.value,
        tools=["browser"],
        auto_start=True,
        config={"channels": ["general", "engineering"]},
    )

    assert agent.name == "test-agent"
    assert agent.role == "Test role"
    assert agent.status == "created"
    assert agent.tools == ["browser"]
    assert agent.auto_start is True
    assert agent.config["channels"] == ["general", "engineering"]


def test_agent_to_dict():
    """Test Agent to_dict conversion."""
    agent = Agent(
        id="test-id",
        name="test-agent",
        role="Test role",
        status=AgentStatus.ACTIVE.value,
        tools=["browser", "file"],
        model="claude-sonnet-4-20250514",
        auto_start=True,
        config={"channels": ["general", "dev"]},
    )

    data = agent.to_dict()
    assert data["id"] == "test-id"
    assert data["name"] == "test-agent"
    assert data["role"] == "Test role"
    assert data["status"] == "active"
    assert data["tools"] == ["browser", "file"]
    assert data["model"] == "claude-sonnet-4-20250514"
    assert data["auto_start"] is True
    assert data["channels"] == ["general", "dev"]


def test_agent_to_dict_default_channels():
    """Test Agent to_dict with default channels."""
    agent = Agent(
        id="test-id",
        name="test-agent",
        role="Test role",
        status=AgentStatus.ACTIVE.value,
        tools=[],
        config={},  # No channels specified
    )

    data = agent.to_dict()
    assert data["channels"] == ["general"]  # Should default to general


def test_message_model():
    """Test Message model creation."""
    message = Message(
        agent_id="agent-id",
        role="user",
        content="Hello, agent!",
        message_metadata={"source": "cli"},
    )

    assert message.agent_id == "agent-id"
    assert message.role == "user"
    assert message.content == "Hello, agent!"
    assert message.message_metadata == {"source": "cli"}


def test_tool_call_model():
    """Test ToolCall model creation."""
    tool_call = ToolCall(
        agent_id="agent-id",
        tool_name="browser",
        input_data={"url": "https://example.com"},
        status="pending",
    )

    assert tool_call.tool_name == "browser"
    assert tool_call.input_data == {"url": "https://example.com"}
    assert tool_call.status == "pending"


def test_audit_log_model():
    """Test AuditLog model creation."""
    log = AuditLog(
        level="warning",
        event="unauthorized_tool_access",
        agent_id="agent-id",
        details={"tool": "file", "path": "/etc/passwd"},
    )

    assert log.level == "warning"
    assert log.event == "unauthorized_tool_access"
    assert log.agent_id == "agent-id"
    assert "tool" in log.details


def test_security_rule_model():
    """Test SecurityRule model creation."""
    rule = SecurityRule(
        name="loop_detection",
        rule_type="loop",
        config={"threshold": 10, "window_seconds": 60},
        action="pause",
        enabled=True,
        priority=100,
    )

    assert rule.name == "loop_detection"
    assert rule.rule_type == "loop"
    assert rule.action == "pause"
    assert rule.enabled is True


def test_security_rule_to_dict():
    """Test SecurityRule to_dict conversion."""
    rule = SecurityRule(
        id="rule-id",
        name="test_rule",
        description="Test description",
        rule_type="pattern",
        config={"pattern": ".*secret.*"},
        action="block",
        enabled=True,
        priority=50,
    )

    data = rule.to_dict()
    assert data["id"] == "rule-id"
    assert data["name"] == "test_rule"
    assert data["type"] == "pattern"
    assert data["action"] == "block"
    assert data["enabled"] is True


def test_channel_model():
    """Test Channel model creation."""
    channel = Channel(
        name="engineering",
        description="Engineering team channel",
        is_default=False,
    )

    assert channel.name == "engineering"
    assert channel.description == "Engineering team channel"
    assert channel.is_default is False


def test_channel_to_dict():
    """Test Channel to_dict conversion."""
    channel = Channel(
        id="channel-id",
        name="general",
        description="Default channel for all agents",
        is_default=True,
    )

    data = channel.to_dict()
    assert data["id"] == "channel-id"
    assert data["name"] == "general"
    assert data["description"] == "Default channel for all agents"
    assert data["is_default"] is True
