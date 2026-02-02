"""Tool executor - executes tools inside agent containers."""

import json
import logging
from typing import Any

logger = logging.getLogger("moldy.agent_runtime.tool_executor")


class ToolExecutor:
    """Executes tools for an agent."""

    def __init__(self, agent_id: str, allowed_tools: list[str]):
        self.agent_id = agent_id
        self.allowed_tools = [t.strip() for t in allowed_tools if t.strip()]
        self._tools: dict[str, Any] = {}

        self._register_tools()

    def _register_tools(self) -> None:
        """Register available tools."""
        # Register tools based on what's allowed
        from moldy.tools.browser import BrowserTool

        tool_registry = {
            "browser": BrowserTool,
        }

        for tool_name in self.allowed_tools:
            if tool_name in tool_registry:
                self._tools[tool_name] = tool_registry[tool_name]()
                logger.info(f"Registered tool: {tool_name}")
            else:
                logger.warning(f"Unknown tool: {tool_name}")

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        """Get tool definitions for LLM."""
        definitions = []
        for name, tool in self._tools.items():
            definitions.append({
                "name": name,
                "description": tool.description,
                "parameters": tool.parameters,
            })
        return definitions

    async def execute(self, tool_name: str, input_data: dict[str, Any]) -> dict[str, Any]:
        """Execute a tool.

        Args:
            tool_name: Name of the tool to execute
            input_data: Input parameters for the tool

        Returns:
            Tool execution result
        """
        # Check if tool is allowed
        if tool_name not in self.allowed_tools:
            logger.warning(f"Unauthorized tool access attempt: {tool_name}")
            return {
                "error": f"Tool '{tool_name}' is not authorized for this agent",
                "allowed_tools": self.allowed_tools,
            }

        # Get tool instance
        tool = self._tools.get(tool_name)
        if not tool:
            return {
                "error": f"Tool '{tool_name}' is not available",
            }

        # Execute the tool
        try:
            logger.info(f"Executing tool {tool_name} with input: {json.dumps(input_data)[:100]}")
            result = await tool.execute(**input_data)
            logger.info(f"Tool {tool_name} completed successfully")
            return result
        except Exception as e:
            logger.error(f"Tool {tool_name} failed: {e}")
            return {
                "error": f"Tool execution failed: {e}",
            }
