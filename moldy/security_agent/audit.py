"""Audit logging - append-only security audit trail."""

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from moldy.core.config import settings
from moldy.db.models import AuditLog
from moldy.db.session import get_db_context

logger = logging.getLogger("moldy.security_agent.audit")


class AuditLogger:
    """Append-only audit logger for security events."""

    def __init__(self):
        self._log_dir = settings.audit_log_path
        self._current_log_file: Path | None = None
        self._file_handle = None

    async def initialize(self) -> None:
        """Initialize the audit logger."""
        # Create audit log directory
        self._log_dir.mkdir(parents=True, exist_ok=True)

        # Set permissions (owner read/write only)
        os.chmod(self._log_dir, 0o700)

        # Create initial log file
        self._rotate_log_file()

        logger.info(f"Audit logger initialized at {self._log_dir}")

    def _rotate_log_file(self) -> None:
        """Create a new log file for the current period."""
        # Close existing file
        if self._file_handle:
            self._file_handle.close()

        # Create new file with timestamp
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        self._current_log_file = self._log_dir / f"audit_{timestamp}.jsonl"

        # Open in append mode
        self._file_handle = open(self._current_log_file, "a")

        # Set file permissions (owner read/write, append only)
        os.chmod(self._current_log_file, 0o600)

        logger.info(f"Rotated to new audit log: {self._current_log_file}")

    async def log(
        self,
        level: str,
        event: str,
        agent_id: str | None = None,
        details: dict[str, Any] | None = None,
        source: str = "security_agent",
    ) -> None:
        """Log a security event.

        This is append-only - events cannot be modified or deleted.
        """
        timestamp = datetime.now(timezone.utc)

        # Create log entry
        entry = {
            "timestamp": timestamp.isoformat(),
            "level": level,
            "event": event,
            "agent_id": agent_id,
            "details": details or {},
            "source": source,
        }

        # Write to file (append-only)
        await self._write_to_file(entry)

        # Also store in database
        await self._write_to_database(timestamp, level, event, agent_id, details, source)

        # Log to standard logger for monitoring
        log_msg = f"[{level.upper()}] {event}"
        if agent_id:
            log_msg += f" (agent: {agent_id})"
        if details:
            log_msg += f" - {json.dumps(details)}"

        if level == "violation":
            logger.warning(log_msg)
        elif level == "blocked":
            logger.warning(log_msg)
        elif level == "warning":
            logger.warning(log_msg)
        else:
            logger.info(log_msg)

    async def _write_to_file(self, entry: dict[str, Any]) -> None:
        """Write entry to audit log file."""
        if not self._file_handle:
            self._rotate_log_file()

        line = json.dumps(entry) + "\n"
        self._file_handle.write(line)
        self._file_handle.flush()  # Ensure immediate write

        # Check if file size exceeds limit (10MB)
        if self._current_log_file and self._current_log_file.stat().st_size > 10 * 1024 * 1024:
            self._rotate_log_file()

    async def _write_to_database(
        self,
        timestamp: datetime,
        level: str,
        event: str,
        agent_id: str | None,
        details: dict[str, Any] | None,
        source: str,
    ) -> None:
        """Write entry to database."""
        try:
            async with get_db_context() as session:
                log_entry = AuditLog(
                    timestamp=timestamp,
                    level=level,
                    event=event,
                    agent_id=agent_id,
                    details=details or {},
                    source=source,
                )
                session.add(log_entry)
        except Exception as e:
            # Don't fail if database write fails - file is the source of truth
            logger.error(f"Failed to write audit log to database: {e}")

    async def get_recent_logs(
        self,
        limit: int = 100,
        level: str | None = None,
        agent_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Get recent audit logs."""
        async with get_db_context() as session:
            from sqlalchemy import select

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
                    "timestamp": log.timestamp.isoformat(),
                    "level": log.level,
                    "event": log.event,
                    "agent_id": log.agent_id,
                    "details": log.details,
                    "source": log.source,
                }
                for log in logs
            ]

    async def get_violations(
        self,
        agent_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Get security violations."""
        return await self.get_recent_logs(
            limit=limit,
            level="violation",
            agent_id=agent_id,
        )

    async def get_blocked_actions(
        self,
        agent_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Get blocked actions."""
        return await self.get_recent_logs(
            limit=limit,
            level="blocked",
            agent_id=agent_id,
        )

    def close(self) -> None:
        """Close the audit logger."""
        if self._file_handle:
            self._file_handle.close()
            self._file_handle = None
