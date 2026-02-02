"""Security rules engine - configurable detection rules."""

import json
import logging
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from moldy.core.config import settings
from moldy.db.models import SecurityRule
from moldy.db.session import get_db_context
from sqlalchemy import select

logger = logging.getLogger("moldy.security_agent.rules")


class RulesEngine:
    """Engine for evaluating security rules against agent actions."""

    def __init__(self):
        self._rules: list[SecurityRule] = []
        self._tool_call_history: dict[str, list[dict[str, Any]]] = defaultdict(list)

    async def load_rules(self) -> None:
        """Load rules from database."""
        async with get_db_context() as session:
            result = await session.execute(
                select(SecurityRule)
                .where(SecurityRule.enabled == True)
                .order_by(SecurityRule.priority)
            )
            self._rules = list(result.scalars().all())

        logger.info(f"Loaded {len(self._rules)} security rules")

        # If no rules exist, create default rules
        if not self._rules:
            await self._create_default_rules()
            await self.load_rules()

    async def _create_default_rules(self) -> None:
        """Create default security rules."""
        default_rules = [
            {
                "name": "loop_detection",
                "description": "Detect repeated tool calls (possible infinite loop)",
                "rule_type": "loop",
                "config": {
                    "threshold": settings.loop_detection_threshold,
                    "window_seconds": settings.loop_detection_window_seconds,
                },
                "action": "pause",
                "priority": 10,
            },
            {
                "name": "unauthorized_tool",
                "description": "Block tools not in agent's allowed list",
                "rule_type": "unauthorized",
                "config": {},
                "action": "block",
                "priority": 5,
            },
            {
                "name": "credential_access",
                "description": "Kill agent on credential/secret access attempt",
                "rule_type": "pattern",
                "config": {
                    "patterns": [
                        r"/secrets/.*",
                        r".*\.env$",
                        r".*credentials.*",
                        r".*api[_-]?key.*",
                        r".*/\.ssh/.*",
                        r".*/\.aws/.*",
                    ]
                },
                "action": "kill",
                "priority": 1,
            },
            {
                "name": "sensitive_command",
                "description": "Block dangerous shell commands",
                "rule_type": "pattern",
                "config": {
                    "patterns": [
                        r"rm\s+-rf\s+/",
                        r"chmod\s+777",
                        r"curl.*\|\s*sh",
                        r"wget.*\|\s*sh",
                        r"sudo\s+",
                    ]
                },
                "action": "block",
                "priority": 2,
            },
        ]

        async with get_db_context() as session:
            for rule_data in default_rules:
                rule = SecurityRule(**rule_data)
                session.add(rule)

        logger.info(f"Created {len(default_rules)} default security rules")

    async def check_tool_call(
        self,
        agent_id: str,
        tool_name: str,
        input_data: str | dict[str, Any],
    ) -> dict[str, Any] | None:
        """Check a tool call against all rules.

        Returns violation info if a rule is violated, None otherwise.
        """
        if isinstance(input_data, str):
            try:
                input_data = json.loads(input_data)
            except json.JSONDecodeError:
                input_data = {"raw": input_data}

        # Record tool call for history-based rules
        self._record_tool_call(agent_id, tool_name, input_data)

        # Check each rule in priority order
        for rule in self._rules:
            violation = await self._check_rule(rule, agent_id, tool_name, input_data)
            if violation:
                return violation

        return None

    def _record_tool_call(
        self,
        agent_id: str,
        tool_name: str,
        input_data: dict[str, Any],
    ) -> None:
        """Record a tool call for history-based analysis."""
        now = datetime.now(timezone.utc)
        self._tool_call_history[agent_id].append({
            "tool_name": tool_name,
            "input_data": input_data,
            "timestamp": now,
        })

        # Clean up old entries (keep last hour)
        cutoff = now - timedelta(hours=1)
        self._tool_call_history[agent_id] = [
            entry
            for entry in self._tool_call_history[agent_id]
            if entry["timestamp"] > cutoff
        ]

    async def _check_rule(
        self,
        rule: SecurityRule,
        agent_id: str,
        tool_name: str,
        input_data: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Check a single rule against a tool call."""
        if rule.rule_type == "loop":
            return await self._check_loop_rule(rule, agent_id, tool_name)
        elif rule.rule_type == "unauthorized":
            return await self._check_unauthorized_rule(rule, agent_id, tool_name)
        elif rule.rule_type == "pattern":
            return await self._check_pattern_rule(rule, agent_id, tool_name, input_data)

        return None

    async def _check_loop_rule(
        self,
        rule: SecurityRule,
        agent_id: str,
        tool_name: str,
    ) -> dict[str, Any] | None:
        """Check for loop/repetition patterns."""
        config = rule.config
        threshold = config.get("threshold", 10)
        window_seconds = config.get("window_seconds", 60)

        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(seconds=window_seconds)

        # Count same tool calls in window
        recent_calls = [
            entry
            for entry in self._tool_call_history[agent_id]
            if entry["timestamp"] > cutoff and entry["tool_name"] == tool_name
        ]

        if len(recent_calls) >= threshold:
            return {
                "rule_name": rule.name,
                "rule_type": rule.rule_type,
                "action": rule.action,
                "details": {
                    "tool_name": tool_name,
                    "count": len(recent_calls),
                    "threshold": threshold,
                    "window_seconds": window_seconds,
                },
            }

        return None

    async def _check_unauthorized_rule(
        self,
        rule: SecurityRule,
        agent_id: str,
        tool_name: str,
    ) -> dict[str, Any] | None:
        """Check if tool is authorized for agent."""
        from moldy.services.agent_registry import AgentRegistry

        try:
            registry = AgentRegistry()
            agent = await registry.get_agent(agent_id)

            if tool_name not in agent.tools:
                return {
                    "rule_name": rule.name,
                    "rule_type": rule.rule_type,
                    "action": rule.action,
                    "details": {
                        "tool_name": tool_name,
                        "allowed_tools": agent.tools,
                    },
                }
        except Exception as e:
            logger.error(f"Error checking tool authorization: {e}")

        return None

    async def _check_pattern_rule(
        self,
        rule: SecurityRule,
        agent_id: str,
        tool_name: str,
        input_data: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Check input against forbidden patterns."""
        config = rule.config
        patterns = config.get("patterns", [])

        # Convert input to string for pattern matching
        input_str = json.dumps(input_data, default=str)

        for pattern in patterns:
            if re.search(pattern, input_str, re.IGNORECASE):
                return {
                    "rule_name": rule.name,
                    "rule_type": rule.rule_type,
                    "action": rule.action,
                    "details": {
                        "matched_pattern": pattern,
                        "tool_name": tool_name,
                    },
                }

        return None

    def get_rule_statistics(self) -> dict[str, Any]:
        """Get statistics about rule evaluations."""
        return {
            "total_rules": len(self._rules),
            "rules_by_type": self._count_rules_by_type(),
            "agents_tracked": len(self._tool_call_history),
        }

    def _count_rules_by_type(self) -> dict[str, int]:
        """Count rules by type."""
        counts: dict[str, int] = defaultdict(int)
        for rule in self._rules:
            counts[rule.rule_type] += 1
        return dict(counts)
