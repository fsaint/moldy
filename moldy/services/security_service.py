"""Security service - manages security rules and audit logs."""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from moldy.db.models import AuditLog, SecurityRule
from moldy.db.session import get_db_context


class SecurityService:
    """Service for security monitoring and audit logging."""

    async def get_status(self) -> dict[str, Any]:
        """Get security agent status."""
        async with get_db_context() as session:
            # Count violations
            result = await session.execute(
                select(AuditLog).where(AuditLog.level == "violation")
            )
            violations = len(result.scalars().all())

            # Count blocked actions
            result = await session.execute(
                select(AuditLog).where(AuditLog.level == "blocked")
            )
            blocked = len(result.scalars().all())

            # Count active rules
            result = await session.execute(
                select(SecurityRule).where(SecurityRule.enabled == True)
            )
            active_rules = len(result.scalars().all())

            return {
                "status": "active",
                "uptime": "running",  # Would be calculated from startup time
                "total_violations": violations,
                "blocked_actions": blocked,
                "active_rules": active_rules,
            }

    async def get_logs(
        self,
        limit: int = 50,
        level: str | None = None,
        agent_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Get audit logs."""
        async with get_db_context() as session:
            query = select(AuditLog).order_by(AuditLog.timestamp.desc()).limit(limit)

            if level:
                query = query.where(AuditLog.level == level)
            if agent_id:
                query = query.where(AuditLog.agent_id == agent_id)

            result = await session.execute(query)
            logs = result.scalars().all()

            return [
                {
                    "id": log.id,
                    "timestamp": log.timestamp.isoformat() if log.timestamp else None,
                    "level": log.level,
                    "event": log.event,
                    "agent_id": log.agent_id,
                    "details": str(log.details)[:100] if log.details else "",
                    "source": log.source,
                }
                for log in logs
            ]

    async def log_event(
        self,
        level: str,
        event: str,
        agent_id: str | None = None,
        details: dict[str, Any] | None = None,
        source: str = "system",
    ) -> AuditLog:
        """Log a security event."""
        async with get_db_context() as session:
            log = AuditLog(
                level=level,
                event=event,
                agent_id=agent_id,
                details=details or {},
                source=source,
            )
            session.add(log)
            await session.flush()
            await session.refresh(log)
            return log

    async def list_rules(self) -> list[dict[str, Any]]:
        """List all security rules."""
        async with get_db_context() as session:
            result = await session.execute(
                select(SecurityRule).order_by(SecurityRule.priority)
            )
            rules = result.scalars().all()
            return [rule.to_dict() for rule in rules]

    async def get_rule(self, rule_id: str) -> dict[str, Any] | None:
        """Get a security rule by ID."""
        async with get_db_context() as session:
            result = await session.execute(
                select(SecurityRule).where(SecurityRule.id == rule_id)
            )
            rule = result.scalar_one_or_none()
            return rule.to_dict() if rule else None

    async def create_rule(
        self,
        name: str,
        rule_type: str,
        action: str,
        description: str | None = None,
        config: dict[str, Any] | None = None,
        enabled: bool = True,
        priority: int = 100,
    ) -> dict[str, Any]:
        """Create a new security rule."""
        async with get_db_context() as session:
            rule = SecurityRule(
                name=name,
                description=description,
                rule_type=rule_type,
                config=config or {},
                action=action,
                enabled=enabled,
                priority=priority,
            )
            session.add(rule)
            await session.flush()
            await session.refresh(rule)
            return rule.to_dict()

    async def update_rule(
        self,
        rule_id: str,
        description: str | None = None,
        config: dict[str, Any] | None = None,
        action: str | None = None,
        enabled: bool | None = None,
        priority: int | None = None,
    ) -> dict[str, Any] | None:
        """Update a security rule."""
        async with get_db_context() as session:
            result = await session.execute(
                select(SecurityRule).where(SecurityRule.id == rule_id)
            )
            rule = result.scalar_one_or_none()

            if not rule:
                return None

            if description is not None:
                rule.description = description
            if config is not None:
                rule.config = config
            if action is not None:
                rule.action = action
            if enabled is not None:
                rule.enabled = enabled
            if priority is not None:
                rule.priority = priority

            await session.flush()
            await session.refresh(rule)
            return rule.to_dict()

    async def delete_rule(self, rule_id: str) -> bool:
        """Delete a security rule."""
        async with get_db_context() as session:
            result = await session.execute(
                select(SecurityRule).where(SecurityRule.id == rule_id)
            )
            rule = result.scalar_one_or_none()

            if not rule:
                return False

            await session.delete(rule)
            return True

    async def check_tool_allowed(self, agent_id: str, tool_name: str) -> bool:
        """Check if a tool is allowed for an agent."""
        from moldy.services.agent_registry import AgentRegistry

        registry = AgentRegistry()
        agent = await registry.get_agent(agent_id)

        if tool_name not in agent.tools:
            await self.log_event(
                level="blocked",
                event="unauthorized_tool_access",
                agent_id=agent_id,
                details={"tool": tool_name, "allowed_tools": agent.tools},
            )
            return False

        return True
