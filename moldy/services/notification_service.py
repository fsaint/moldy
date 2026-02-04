"""Notification service - sends notifications via Telegram and other channels."""

import logging
from typing import Any

import httpx

from moldy.core.config import settings

logger = logging.getLogger(__name__)

TELEGRAM_API_URL = "https://api.telegram.org/bot{token}/sendMessage"


class NotificationService:
    """Service for sending notifications to users."""

    async def send_telegram(self, message: str, parse_mode: str = "HTML") -> bool:
        """Send a message via Telegram.

        Args:
            message: The message to send (supports HTML formatting)
            parse_mode: Telegram parse mode (HTML or Markdown)

        Returns:
            True if sent successfully, False otherwise
        """
        if not settings.telegram_configured:
            logger.debug("Telegram not configured, skipping notification")
            return False

        if not settings.telegram_notifications_enabled:
            logger.debug("Telegram notifications disabled")
            return False

        url = TELEGRAM_API_URL.format(token=settings.telegram_bot_token)
        payload = {
            "chat_id": settings.telegram_chat_id,
            "text": message,
            "parse_mode": parse_mode,
        }

        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(url, json=payload, timeout=10)
                if response.status_code == 200:
                    logger.info("Telegram notification sent successfully")
                    return True
                else:
                    logger.error(f"Telegram API error: {response.status_code} - {response.text}")
                    return False
        except Exception as e:
            logger.error(f"Failed to send Telegram notification: {e}")
            return False

    async def notify_agent_started(self, agent_name: str, agent_role: str) -> bool:
        """Send notification when an agent starts.

        Args:
            agent_name: Name of the agent
            agent_role: Role/description of the agent

        Returns:
            True if notification sent successfully
        """
        # Truncate role if too long
        role_preview = agent_role[:100] + "..." if len(agent_role) > 100 else agent_role

        message = (
            f"🤖 <b>Agent Started</b>\n\n"
            f"<b>Name:</b> {agent_name}\n"
            f"<b>Role:</b> {role_preview}\n\n"
            f"<i>Chat with this agent at:</i>\n"
            f"http://localhost:8080/ui/chat"
        )

        return await self.send_telegram(message)

    async def notify_agent_stopped(self, agent_name: str) -> bool:
        """Send notification when an agent stops."""
        message = f"⏹️ <b>Agent Stopped:</b> {agent_name}"
        return await self.send_telegram(message)

    async def notify_agent_error(self, agent_name: str, error: str) -> bool:
        """Send notification when an agent encounters an error."""
        message = (
            f"❌ <b>Agent Error</b>\n\n"
            f"<b>Agent:</b> {agent_name}\n"
            f"<b>Error:</b> {error}"
        )
        return await self.send_telegram(message)

    async def notify_system_started(self) -> bool:
        """Send notification when the Moldy system starts."""
        message = (
            f"🦠 <b>Moldy Started</b>\n\n"
            f"The agent orchestration system is now running.\n\n"
            f"<i>Open the UI:</i>\n"
            f"http://localhost:8080/ui/chat"
        )
        return await self.send_telegram(message)

    async def send_custom(self, title: str, body: str, emoji: str = "📢") -> bool:
        """Send a custom notification.

        Args:
            title: Notification title
            body: Notification body
            emoji: Emoji prefix

        Returns:
            True if sent successfully
        """
        message = f"{emoji} <b>{title}</b>\n\n{body}"
        return await self.send_telegram(message)


# Singleton instance
_notification_service: NotificationService | None = None


def get_notification_service() -> NotificationService:
    """Get the notification service singleton."""
    global _notification_service
    if _notification_service is None:
        _notification_service = NotificationService()
    return _notification_service
