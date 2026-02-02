"""Integration tests for security monitoring."""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch


@pytest.mark.asyncio
async def test_audit_logger_initialization(tmp_path):
    """Test audit logger initialization."""
    from moldy.security_agent.audit import AuditLogger

    with patch("moldy.security_agent.audit.settings") as mock_settings:
        mock_settings.audit_log_path = tmp_path / "audit_logs"

        logger = AuditLogger()
        logger._log_dir = tmp_path / "audit_logs"
        await logger.initialize()

        assert logger._log_dir.exists()
        assert logger._current_log_file is not None


@pytest.mark.asyncio
async def test_audit_logger_log_event(tmp_path):
    """Test logging security events."""
    from moldy.security_agent.audit import AuditLogger

    with patch("moldy.security_agent.audit.settings") as mock_settings:
        mock_settings.audit_log_path = tmp_path / "audit_logs"

        logger = AuditLogger()
        logger._log_dir = tmp_path / "audit_logs"
        await logger.initialize()

        # Mock database write
        with patch("moldy.security_agent.audit.get_db_context"):
            await logger.log(
                level="warning",
                event="test_event",
                agent_id="agent-123",
                details={"test": "data"},
            )

        # Verify file was written
        assert logger._current_log_file.exists()
        content = logger._current_log_file.read_text()
        assert "test_event" in content
        assert "agent-123" in content

        logger.close()


@pytest.mark.asyncio
async def test_rules_engine_loop_detection():
    """Test loop detection rule."""
    from moldy.security_agent.rules import RulesEngine
    from moldy.db.models import SecurityRule

    engine = RulesEngine()

    # Create a loop detection rule
    rule = SecurityRule(
        name="loop_detection",
        rule_type="loop",
        config={"threshold": 3, "window_seconds": 60},
        action="pause",
    )
    engine._rules = [rule]

    agent_id = "test-agent"
    tool_name = "browser"

    # First two calls should be fine
    result = await engine.check_tool_call(agent_id, tool_name, {})
    assert result is None

    result = await engine.check_tool_call(agent_id, tool_name, {})
    assert result is None

    # Third call should trigger loop detection
    result = await engine.check_tool_call(agent_id, tool_name, {})
    assert result is not None
    assert result["rule_name"] == "loop_detection"
    assert result["action"] == "pause"


@pytest.mark.asyncio
async def test_rules_engine_pattern_matching():
    """Test pattern matching rule."""
    from moldy.security_agent.rules import RulesEngine
    from moldy.db.models import SecurityRule

    engine = RulesEngine()

    # Create a pattern rule
    rule = SecurityRule(
        name="credential_access",
        rule_type="pattern",
        config={"patterns": [r"/secrets/.*", r".*\.env$"]},
        action="kill",
    )
    engine._rules = [rule]

    # Test matching pattern
    result = await engine.check_tool_call(
        "test-agent",
        "file_read",
        {"path": "/secrets/api_key"},
    )
    assert result is not None
    assert result["rule_name"] == "credential_access"
    assert result["action"] == "kill"

    # Test non-matching pattern
    result = await engine.check_tool_call(
        "test-agent",
        "file_read",
        {"path": "/home/user/document.txt"},
    )
    assert result is None


@pytest.mark.asyncio
async def test_rules_engine_unauthorized_tool(db_session):
    """Test unauthorized tool detection."""
    from moldy.security_agent.rules import RulesEngine
    from moldy.db.models import Agent, SecurityRule

    # Create an agent with limited tools
    agent = Agent(
        id="test-agent-id",
        name="test-agent",
        role="Test",
        tools=["browser"],  # Only browser allowed
    )
    db_session.add(agent)
    await db_session.commit()

    engine = RulesEngine()

    # Create unauthorized rule
    rule = SecurityRule(
        name="unauthorized_tool",
        rule_type="unauthorized",
        config={},
        action="block",
    )
    engine._rules = [rule]

    # Mock the agent registry
    with patch("moldy.security_agent.rules.AgentRegistry") as mock_registry:
        mock_registry_instance = AsyncMock()
        mock_registry_instance.get_agent = AsyncMock(return_value=agent)
        mock_registry.return_value = mock_registry_instance

        # Test authorized tool
        result = await engine.check_tool_call("test-agent-id", "browser", {})
        assert result is None

        # Test unauthorized tool
        result = await engine.check_tool_call("test-agent-id", "file_write", {})
        assert result is not None
        assert result["rule_name"] == "unauthorized_tool"
        assert result["action"] == "block"


@pytest.mark.asyncio
async def test_kill_switch():
    """Test kill switch functionality."""
    from moldy.security_agent.kill_switch import KillSwitch
    from moldy.db.models import Agent, AgentStatus

    kill_switch = KillSwitch()

    # Mock the Docker runtime and database
    with patch("moldy.security_agent.kill_switch.DockerRuntime") as mock_runtime:
        with patch("moldy.security_agent.kill_switch.get_db_context") as mock_db:
            # Setup mock agent
            mock_agent = MagicMock()
            mock_agent.id = "agent-123"
            mock_agent.container_id = "container-123"
            mock_agent.status = AgentStatus.ACTIVE.value

            # Setup mock session
            mock_session = AsyncMock()
            mock_result = MagicMock()
            mock_result.scalar_one_or_none.return_value = mock_agent
            mock_session.execute = AsyncMock(return_value=mock_result)
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock()

            # Setup mock runtime
            mock_runtime_instance = AsyncMock()
            mock_runtime.return_value = mock_runtime_instance

            # Mock audit logger
            with patch("moldy.security_agent.kill_switch.AuditLogger") as mock_audit:
                mock_audit_instance = AsyncMock()
                mock_audit.return_value = mock_audit_instance

                result = await kill_switch.kill_agent("agent-123", "test_reason")

                # Verify container was killed
                mock_runtime_instance.kill_container.assert_called_once_with("container-123")


@pytest.mark.asyncio
async def test_kill_switch_pause():
    """Test pause functionality."""
    from moldy.security_agent.kill_switch import KillSwitch
    from moldy.db.models import Agent, AgentStatus

    kill_switch = KillSwitch()

    with patch("moldy.security_agent.kill_switch.DockerRuntime") as mock_runtime:
        with patch("moldy.security_agent.kill_switch.get_db_context") as mock_db:
            mock_agent = MagicMock()
            mock_agent.id = "agent-123"
            mock_agent.container_id = "container-123"
            mock_agent.status = AgentStatus.ACTIVE.value

            mock_session = AsyncMock()
            mock_result = MagicMock()
            mock_result.scalar_one_or_none.return_value = mock_agent
            mock_session.execute = AsyncMock(return_value=mock_result)
            mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_db.return_value.__aexit__ = AsyncMock()

            mock_runtime_instance = AsyncMock()
            mock_runtime.return_value = mock_runtime_instance

            with patch("moldy.security_agent.kill_switch.AuditLogger") as mock_audit:
                mock_audit_instance = AsyncMock()
                mock_audit.return_value = mock_audit_instance

                result = await kill_switch.pause_agent("agent-123", "loop_detected")

                # Verify container was stopped (not killed)
                mock_runtime_instance.stop_container.assert_called_once()


@pytest.mark.asyncio
async def test_default_rules_creation():
    """Test that default rules are created."""
    from moldy.security_agent.rules import RulesEngine

    engine = RulesEngine()

    with patch("moldy.security_agent.rules.get_db_context") as mock_db:
        # First call returns empty list (no rules)
        # Second call returns the created rules
        mock_session = AsyncMock()

        # First query returns empty
        mock_result_empty = MagicMock()
        mock_result_empty.scalars.return_value.all.return_value = []

        mock_session.execute = AsyncMock(return_value=mock_result_empty)
        mock_session.add = MagicMock()

        mock_db.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_db.return_value.__aexit__ = AsyncMock()

        # This should trigger default rule creation
        await engine.load_rules()

        # Verify rules were added to session
        assert mock_session.add.called
