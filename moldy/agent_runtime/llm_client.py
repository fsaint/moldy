"""LLM client abstraction - supports Anthropic and OpenAI."""

import logging
import os
from typing import Any

logger = logging.getLogger("moldy.agent_runtime.llm_client")


class LLMClient:
    """Unified LLM client supporting multiple providers."""

    def __init__(self, model: str = "claude-sonnet-4-20250514"):
        self.model = model
        self._provider = self._detect_provider(model)
        self._client = None

        self._initialize_client()

    def _detect_provider(self, model: str) -> str:
        """Detect provider from model name."""
        if model.startswith("claude"):
            return "anthropic"
        elif model.startswith("gpt"):
            return "openai"
        else:
            # Default to Anthropic
            return "anthropic"

    def _initialize_client(self) -> None:
        """Initialize the appropriate LLM client."""
        if self._provider == "anthropic":
            api_key = os.environ.get("ANTHROPIC_API_KEY")
            if api_key:
                import anthropic

                self._client = anthropic.AsyncAnthropic(api_key=api_key)
            else:
                logger.warning("ANTHROPIC_API_KEY not set")

        elif self._provider == "openai":
            api_key = os.environ.get("OPENAI_API_KEY")
            if api_key:
                import openai

                self._client = openai.AsyncOpenAI(api_key=api_key)
            else:
                logger.warning("OPENAI_API_KEY not set")

    async def chat(
        self,
        messages: list[dict[str, str]],
        system: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int = 4096,
    ) -> dict[str, Any]:
        """Send a chat request to the LLM.

        Returns:
            dict with 'content' and optionally 'tool_calls'
        """
        if not self._client:
            return {
                "content": "LLM client not configured. Please set API keys.",
                "tool_calls": [],
            }

        if self._provider == "anthropic":
            return await self._chat_anthropic(messages, system, tools, max_tokens)
        elif self._provider == "openai":
            return await self._chat_openai(messages, system, tools, max_tokens)
        else:
            return {"content": f"Unknown provider: {self._provider}", "tool_calls": []}

    async def _chat_anthropic(
        self,
        messages: list[dict[str, str]],
        system: str | None,
        tools: list[dict[str, Any]] | None,
        max_tokens: int,
    ) -> dict[str, Any]:
        """Chat using Anthropic API."""
        try:
            kwargs: dict[str, Any] = {
                "model": self.model,
                "max_tokens": max_tokens,
                "messages": messages,
            }

            if system:
                kwargs["system"] = system

            if tools:
                kwargs["tools"] = self._convert_tools_to_anthropic(tools)

            response = await self._client.messages.create(**kwargs)

            # Parse response
            content = ""
            tool_calls = []

            for block in response.content:
                if block.type == "text":
                    content += block.text
                elif block.type == "tool_use":
                    tool_calls.append({
                        "id": block.id,
                        "name": block.name,
                        "input": block.input,
                    })

            return {"content": content, "tool_calls": tool_calls}

        except Exception as e:
            logger.error(f"Anthropic API error: {e}")
            return {"content": f"Error calling Anthropic API: {e}", "tool_calls": []}

    async def _chat_openai(
        self,
        messages: list[dict[str, str]],
        system: str | None,
        tools: list[dict[str, Any]] | None,
        max_tokens: int,
    ) -> dict[str, Any]:
        """Chat using OpenAI API."""
        try:
            # Prepend system message
            openai_messages = []
            if system:
                openai_messages.append({"role": "system", "content": system})
            openai_messages.extend(messages)

            kwargs: dict[str, Any] = {
                "model": self.model,
                "max_tokens": max_tokens,
                "messages": openai_messages,
            }

            if tools:
                kwargs["tools"] = self._convert_tools_to_openai(tools)

            response = await self._client.chat.completions.create(**kwargs)

            # Parse response
            message = response.choices[0].message
            content = message.content or ""
            tool_calls = []

            if message.tool_calls:
                for tc in message.tool_calls:
                    import json

                    tool_calls.append({
                        "id": tc.id,
                        "name": tc.function.name,
                        "input": json.loads(tc.function.arguments),
                    })

            return {"content": content, "tool_calls": tool_calls}

        except Exception as e:
            logger.error(f"OpenAI API error: {e}")
            return {"content": f"Error calling OpenAI API: {e}", "tool_calls": []}

    def _convert_tools_to_anthropic(
        self, tools: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Convert tools to Anthropic format."""
        return [
            {
                "name": tool["name"],
                "description": tool.get("description", ""),
                "input_schema": tool.get("parameters", {"type": "object", "properties": {}}),
            }
            for tool in tools
        ]

    def _convert_tools_to_openai(
        self, tools: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Convert tools to OpenAI format."""
        return [
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "parameters": tool.get("parameters", {"type": "object", "properties": {}}),
                },
            }
            for tool in tools
        ]
