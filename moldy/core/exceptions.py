"""Custom exceptions for Moldy."""

from typing import Any


class MoldyError(Exception):
    """Base exception for all Moldy errors."""

    def __init__(self, message: str, details: dict[str, Any] | None = None):
        self.message = message
        self.details = details or {}
        super().__init__(message)


class ConfigurationError(MoldyError):
    """Configuration-related errors."""

    pass


class AgentError(MoldyError):
    """Agent-related errors."""

    pass


class AgentNotFoundError(AgentError):
    """Agent not found."""

    def __init__(self, agent_id: str):
        super().__init__(f"Agent not found: {agent_id}", {"agent_id": agent_id})


class AgentAlreadyExistsError(AgentError):
    """Agent already exists."""

    def __init__(self, name: str):
        super().__init__(f"Agent already exists: {name}", {"name": name})


class AgentStateError(AgentError):
    """Invalid agent state transition."""

    def __init__(self, agent_id: str, current_state: str, requested_action: str):
        super().__init__(
            f"Cannot {requested_action} agent {agent_id} in state {current_state}",
            {
                "agent_id": agent_id,
                "current_state": current_state,
                "requested_action": requested_action,
            },
        )


class ContainerError(MoldyError):
    """Docker container-related errors."""

    pass


class ContainerNotFoundError(ContainerError):
    """Container not found."""

    def __init__(self, container_id: str):
        super().__init__(f"Container not found: {container_id}", {"container_id": container_id})


class SecurityError(MoldyError):
    """Security-related errors."""

    pass


class SecurityViolationError(SecurityError):
    """Security policy violation."""

    def __init__(self, agent_id: str, violation_type: str, details: str):
        super().__init__(
            f"Security violation by agent {agent_id}: {violation_type}",
            {"agent_id": agent_id, "violation_type": violation_type, "details": details},
        )


class AuthenticationError(MoldyError):
    """Authentication errors."""

    pass


class AuthorizationError(MoldyError):
    """Authorization errors."""

    pass


class ToolError(MoldyError):
    """Tool execution errors."""

    pass


class ToolNotFoundError(ToolError):
    """Tool not found."""

    def __init__(self, tool_name: str):
        super().__init__(f"Tool not found: {tool_name}", {"tool_name": tool_name})


class ToolNotAllowedError(ToolError):
    """Tool not allowed for agent."""

    def __init__(self, agent_id: str, tool_name: str):
        super().__init__(
            f"Tool {tool_name} not allowed for agent {agent_id}",
            {"agent_id": agent_id, "tool_name": tool_name},
        )


class MessageError(MoldyError):
    """Message handling errors."""

    pass


class QueueError(MoldyError):
    """Message queue errors."""

    pass
