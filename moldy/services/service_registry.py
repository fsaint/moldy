"""Service Registry - manages external service integrations for agents."""

import json
import secrets
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from cryptography.fernet import Fernet
from sqlalchemy import select

from moldy.core.config import settings
from moldy.db.session import get_db_context


class ServiceType(str, Enum):
    """Types of external services."""
    OAUTH2 = "oauth2"
    API_KEY = "api_key"
    WEBHOOK = "webhook"
    CHANNEL = "channel"


class ServiceStatus(str, Enum):
    """Service connection status."""
    PENDING = "pending"
    CONNECTED = "connected"
    EXPIRED = "expired"
    REVOKED = "revoked"
    ERROR = "error"


# Service definitions - what services are available
SERVICE_DEFINITIONS = {
    # Google Services
    "gmail": {
        "name": "Gmail",
        "type": ServiceType.OAUTH2,
        "provider": "google",
        "scopes": [
            "https://www.googleapis.com/auth/gmail.readonly",
            "https://www.googleapis.com/auth/gmail.send",
            "https://www.googleapis.com/auth/gmail.compose",
        ],
        "description": "Read and send emails via Gmail",
        "icon": "📧",
    },
    "google_drive": {
        "name": "Google Drive",
        "type": ServiceType.OAUTH2,
        "provider": "google",
        "scopes": [
            "https://www.googleapis.com/auth/drive.readonly",
            "https://www.googleapis.com/auth/drive.file",
        ],
        "description": "Access files in Google Drive",
        "icon": "📁",
    },
    "google_calendar": {
        "name": "Google Calendar",
        "type": ServiceType.OAUTH2,
        "provider": "google",
        "scopes": [
            "https://www.googleapis.com/auth/calendar.readonly",
            "https://www.googleapis.com/auth/calendar.events",
        ],
        "description": "Read and manage calendar events",
        "icon": "📅",
    },
    # Communication Channels (OpenClaw)
    "slack": {
        "name": "Slack",
        "type": ServiceType.OAUTH2,
        "provider": "slack",
        "scopes": ["chat:write", "channels:read", "users:read"],
        "description": "Send and receive Slack messages",
        "icon": "💬",
    },
    "discord": {
        "name": "Discord",
        "type": ServiceType.API_KEY,
        "provider": "discord",
        "description": "Connect to Discord servers",
        "icon": "🎮",
    },
    "telegram": {
        "name": "Telegram",
        "type": ServiceType.API_KEY,
        "provider": "telegram",
        "description": "Send and receive Telegram messages",
        "icon": "✈️",
    },
    "whatsapp": {
        "name": "WhatsApp",
        "type": ServiceType.CHANNEL,
        "provider": "whatsapp",
        "description": "WhatsApp messaging (requires phone pairing)",
        "icon": "📱",
    },
    # Other Services
    "github": {
        "name": "GitHub",
        "type": ServiceType.OAUTH2,
        "provider": "github",
        "scopes": ["repo", "read:user"],
        "description": "Access GitHub repositories",
        "icon": "🐙",
    },
    "notion": {
        "name": "Notion",
        "type": ServiceType.OAUTH2,
        "provider": "notion",
        "scopes": [],
        "description": "Read and write Notion pages",
        "icon": "📝",
    },
    "linear": {
        "name": "Linear",
        "type": ServiceType.API_KEY,
        "provider": "linear",
        "description": "Manage Linear issues",
        "icon": "📊",
    },
}

# OAuth provider configurations
OAUTH_PROVIDERS = {
    "google": {
        "auth_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_url": "https://oauth2.googleapis.com/token",
        "userinfo_url": "https://www.googleapis.com/oauth2/v2/userinfo",
    },
    "slack": {
        "auth_url": "https://slack.com/oauth/v2/authorize",
        "token_url": "https://slack.com/api/oauth.v2.access",
    },
    "github": {
        "auth_url": "https://github.com/login/oauth/authorize",
        "token_url": "https://github.com/login/oauth/access_token",
        "userinfo_url": "https://api.github.com/user",
    },
    "notion": {
        "auth_url": "https://api.notion.com/v1/oauth/authorize",
        "token_url": "https://api.notion.com/v1/oauth/token",
    },
}


class ServiceRegistry:
    """Registry for managing external service integrations."""

    def __init__(self):
        # Encryption key for storing credentials
        self._cipher = self._get_cipher()

    def _get_cipher(self) -> Fernet:
        """Get Fernet cipher for credential encryption."""
        # Derive a key from the secret key
        import hashlib
        import base64
        key = hashlib.sha256(settings.secret_key.encode()).digest()
        return Fernet(base64.urlsafe_b64encode(key))

    def _encrypt(self, data: str) -> str:
        """Encrypt sensitive data."""
        return self._cipher.encrypt(data.encode()).decode()

    def _decrypt(self, data: str) -> str:
        """Decrypt sensitive data."""
        return self._cipher.decrypt(data.encode()).decode()

    def list_available_services(self) -> list[dict[str, Any]]:
        """List all available service definitions."""
        return [
            {
                "id": service_id,
                "name": svc["name"],
                "type": svc["type"],
                "description": svc["description"],
                "icon": svc["icon"],
                "provider": svc.get("provider"),
            }
            for service_id, svc in SERVICE_DEFINITIONS.items()
        ]

    def get_service_definition(self, service_id: str) -> dict[str, Any] | None:
        """Get a service definition by ID."""
        return SERVICE_DEFINITIONS.get(service_id)

    async def provision_service(
        self,
        agent_id: str,
        service_id: str,
        credentials: dict[str, Any],
    ) -> dict[str, Any]:
        """Provision a service for an agent.

        Args:
            agent_id: The agent to provision for
            service_id: The service to provision
            credentials: Service credentials (will be encrypted)

        Returns:
            The created service connection
        """
        service_def = SERVICE_DEFINITIONS.get(service_id)
        if not service_def:
            raise ValueError(f"Unknown service: {service_id}")

        # Encrypt credentials
        encrypted_creds = self._encrypt(json.dumps(credentials))

        async with get_db_context() as session:
            from moldy.db.models import AgentService

            # Check if already provisioned
            result = await session.execute(
                select(AgentService).where(
                    AgentService.agent_id == agent_id,
                    AgentService.service_id == service_id,
                )
            )
            existing = result.scalar_one_or_none()

            if existing:
                # Update existing
                existing.credentials = encrypted_creds
                existing.status = ServiceStatus.CONNECTED.value
                existing.updated_at = datetime.now(timezone.utc)
                connection = existing
            else:
                # Create new
                connection = AgentService(
                    agent_id=agent_id,
                    service_id=service_id,
                    service_type=service_def["type"],
                    credentials=encrypted_creds,
                    status=ServiceStatus.CONNECTED.value,
                    config={},
                )
                session.add(connection)

            await session.flush()
            await session.refresh(connection)

            return {
                "id": connection.id,
                "agent_id": agent_id,
                "service_id": service_id,
                "service_name": service_def["name"],
                "status": connection.status,
                "created_at": connection.created_at.isoformat(),
            }

    async def revoke_service(self, agent_id: str, service_id: str) -> bool:
        """Revoke a service from an agent."""
        async with get_db_context() as session:
            from moldy.db.models import AgentService

            result = await session.execute(
                select(AgentService).where(
                    AgentService.agent_id == agent_id,
                    AgentService.service_id == service_id,
                )
            )
            connection = result.scalar_one_or_none()

            if connection:
                connection.status = ServiceStatus.REVOKED.value
                connection.credentials = ""  # Clear credentials
                return True
            return False

    async def get_agent_services(self, agent_id: str) -> list[dict[str, Any]]:
        """Get all services provisioned for an agent."""
        async with get_db_context() as session:
            from moldy.db.models import AgentService

            result = await session.execute(
                select(AgentService).where(AgentService.agent_id == agent_id)
            )
            connections = result.scalars().all()

            return [
                {
                    "id": conn.id,
                    "service_id": conn.service_id,
                    "service_name": SERVICE_DEFINITIONS.get(conn.service_id, {}).get("name", conn.service_id),
                    "service_icon": SERVICE_DEFINITIONS.get(conn.service_id, {}).get("icon", "🔌"),
                    "status": conn.status,
                    "created_at": conn.created_at.isoformat() if conn.created_at else None,
                }
                for conn in connections
            ]

    async def get_service_credentials(
        self,
        agent_id: str,
        service_id: str,
    ) -> dict[str, Any] | None:
        """Get decrypted credentials for a service.

        Only call this when actually needed (e.g., when starting an agent).
        """
        async with get_db_context() as session:
            from moldy.db.models import AgentService

            result = await session.execute(
                select(AgentService).where(
                    AgentService.agent_id == agent_id,
                    AgentService.service_id == service_id,
                    AgentService.status == ServiceStatus.CONNECTED.value,
                )
            )
            connection = result.scalar_one_or_none()

            if connection and connection.credentials:
                try:
                    return json.loads(self._decrypt(connection.credentials))
                except Exception:
                    return None
            return None

    async def get_all_agent_credentials(self, agent_id: str) -> dict[str, dict[str, Any]]:
        """Get all decrypted credentials for an agent.

        Returns a dict mapping service_id to credentials.
        """
        async with get_db_context() as session:
            from moldy.db.models import AgentService

            result = await session.execute(
                select(AgentService).where(
                    AgentService.agent_id == agent_id,
                    AgentService.status == ServiceStatus.CONNECTED.value,
                )
            )
            connections = result.scalars().all()

            credentials = {}
            for conn in connections:
                if conn.credentials:
                    try:
                        credentials[conn.service_id] = json.loads(
                            self._decrypt(conn.credentials)
                        )
                    except Exception:
                        pass

            return credentials

    def generate_oauth_url(
        self,
        service_id: str,
        redirect_uri: str,
        state: str | None = None,
    ) -> str | None:
        """Generate OAuth authorization URL for a service."""
        service_def = SERVICE_DEFINITIONS.get(service_id)
        if not service_def or service_def["type"] != ServiceType.OAUTH2:
            return None

        provider = service_def.get("provider")
        provider_config = OAUTH_PROVIDERS.get(provider)
        if not provider_config:
            return None

        # Get client ID from settings
        client_id = getattr(settings, f"{provider}_client_id", None)
        if not client_id:
            return None

        state = state or secrets.token_urlsafe(32)
        scopes = " ".join(service_def.get("scopes", []))

        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": scopes,
            "state": state,
            "access_type": "offline",
            "prompt": "consent",
        }

        from urllib.parse import urlencode
        return f"{provider_config['auth_url']}?{urlencode(params)}"
