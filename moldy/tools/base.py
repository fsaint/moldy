"""Base tool class - interface for all tools."""

from abc import ABC, abstractmethod
from typing import Any


class BaseTool(ABC):
    """Base class for all tools."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Tool name."""
        pass

    @property
    @abstractmethod
    def description(self) -> str:
        """Tool description for LLM."""
        pass

    @property
    @abstractmethod
    def parameters(self) -> dict[str, Any]:
        """JSON schema for tool parameters."""
        pass

    @abstractmethod
    async def execute(self, **kwargs: Any) -> dict[str, Any]:
        """Execute the tool with given parameters.

        Args:
            **kwargs: Tool-specific parameters

        Returns:
            Dictionary containing the tool result
        """
        pass

    def validate_params(self, **kwargs: Any) -> bool:
        """Validate parameters against the schema.

        Default implementation - subclasses can override.
        """
        return True


class ToolRegistry:
    """Registry for managing available tools."""

    _instance = None
    _tools: dict[str, type[BaseTool]] = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    @classmethod
    def register(cls, tool_class: type[BaseTool]) -> type[BaseTool]:
        """Register a tool class."""
        instance = tool_class()
        cls._tools[instance.name] = tool_class
        return tool_class

    @classmethod
    def get(cls, name: str) -> type[BaseTool] | None:
        """Get a tool class by name."""
        return cls._tools.get(name)

    @classmethod
    def list_tools(cls) -> list[str]:
        """List all registered tool names."""
        return list(cls._tools.keys())

    @classmethod
    def get_tool_definitions(cls) -> list[dict[str, Any]]:
        """Get definitions for all tools."""
        definitions = []
        for name, tool_class in cls._tools.items():
            tool = tool_class()
            definitions.append({
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            })
        return definitions
