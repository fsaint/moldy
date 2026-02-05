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


# Available scopes for each service with human-readable descriptions
# Format: "short_name": {"scope": "full.scope.url", "description": "What it allows"}
SERVICE_SCOPES = {
    "gmail": {
        "read": {
            "scope": "https://www.googleapis.com/auth/gmail.readonly",
            "description": "Read emails and labels",
        },
        "send": {
            "scope": "https://www.googleapis.com/auth/gmail.send",
            "description": "Send emails on your behalf",
        },
        "compose": {
            "scope": "https://www.googleapis.com/auth/gmail.compose",
            "description": "Create and edit drafts",
        },
        "modify": {
            "scope": "https://www.googleapis.com/auth/gmail.modify",
            "description": "Read, send, delete, and manage labels",
        },
        "full": {
            "scope": "https://mail.google.com/",
            "description": "Full access to Gmail (read, send, delete, manage)",
        },
    },
    "google_drive": {
        "read": {
            "scope": "https://www.googleapis.com/auth/drive.readonly",
            "description": "View files in Drive",
        },
        "file": {
            "scope": "https://www.googleapis.com/auth/drive.file",
            "description": "View and manage files created by this app",
        },
        "full": {
            "scope": "https://www.googleapis.com/auth/drive",
            "description": "Full access to all Drive files",
        },
    },
    "google_calendar": {
        "read": {
            "scope": "https://www.googleapis.com/auth/calendar.readonly",
            "description": "View calendar events",
        },
        "events": {
            "scope": "https://www.googleapis.com/auth/calendar.events",
            "description": "View and edit events",
        },
        "full": {
            "scope": "https://www.googleapis.com/auth/calendar",
            "description": "Full access to calendars",
        },
    },
    "slack": {
        "read": {
            "scope": "channels:read,users:read",
            "description": "View channels and users",
        },
        "write": {
            "scope": "chat:write",
            "description": "Send messages",
        },
        "history": {
            "scope": "channels:history",
            "description": "View message history",
        },
        "files": {
            "scope": "files:read,files:write",
            "description": "Read and upload files",
        },
    },
    "github": {
        "read": {
            "scope": "read:user,read:org",
            "description": "Read user and organization info",
        },
        "repo": {
            "scope": "repo",
            "description": "Full access to repositories",
        },
        "repo_read": {
            "scope": "public_repo",
            "description": "Access public repositories only",
        },
        "gist": {
            "scope": "gist",
            "description": "Create and manage gists",
        },
        "workflow": {
            "scope": "workflow",
            "description": "Update GitHub Actions workflows",
        },
    },
    "notion": {
        "read": {
            "scope": "",  # Notion uses integration capabilities, not scopes
            "description": "Read pages and databases",
        },
        "write": {
            "scope": "",
            "description": "Read and write pages and databases",
        },
    },
}

# Service definitions - what services are available
SERVICE_DEFINITIONS = {
    # Google Services
    "gmail": {
        "name": "Gmail",
        "type": ServiceType.OAUTH2,
        "provider": "google",
        "default_scopes": ["read", "send"],  # Default scope names
        "available_scopes": ["read", "send", "compose", "modify", "full"],
        "description": "Read and send emails via Gmail",
        "icon": "📧",
    },
    "google_drive": {
        "name": "Google Drive",
        "type": ServiceType.OAUTH2,
        "provider": "google",
        "default_scopes": ["read", "file"],
        "available_scopes": ["read", "file", "full"],
        "description": "Access files in Google Drive",
        "icon": "📁",
    },
    "google_calendar": {
        "name": "Google Calendar",
        "type": ServiceType.OAUTH2,
        "provider": "google",
        "default_scopes": ["read", "events"],
        "available_scopes": ["read", "events", "full"],
        "description": "Read and manage calendar events",
        "icon": "📅",
    },
    # Communication Channels (OpenClaw)
    "slack": {
        "name": "Slack",
        "type": ServiceType.OAUTH2,
        "provider": "slack",
        "default_scopes": ["read", "write"],
        "available_scopes": ["read", "write", "history", "files"],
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
        "default_scopes": ["read", "repo"],
        "available_scopes": ["read", "repo", "repo_read", "gist", "workflow"],
        "description": "Access GitHub repositories",
        "icon": "🐙",
    },
    "notion": {
        "name": "Notion",
        "type": ServiceType.OAUTH2,
        "provider": "notion",
        "default_scopes": ["write"],
        "available_scopes": ["read", "write"],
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
        # Allow unknown service IDs by defaulting to api_key type
        service_type = service_def["type"] if service_def else ServiceType.API_KEY
        service_name = service_def["name"] if service_def else service_id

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
                    service_type=service_type,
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
                "service_name": service_name,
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

    def get_available_scopes(self, service_id: str) -> list[dict[str, str]]:
        """Get available scopes for a service with descriptions.

        Returns list of {"name": "read", "description": "Read emails and labels"}
        """
        service_scopes = SERVICE_SCOPES.get(service_id, {})
        return [
            {"name": name, "description": info["description"]}
            for name, info in service_scopes.items()
        ]

    def resolve_scopes(
        self,
        service_id: str,
        scope_names: list[str] | None = None,
    ) -> list[str]:
        """Resolve scope short names to full OAuth scope strings.

        Args:
            service_id: The service ID (e.g., "gmail")
            scope_names: List of scope short names (e.g., ["read", "send"])
                        If None, uses the service's default scopes.

        Returns:
            List of full OAuth scope strings
        """
        service_def = SERVICE_DEFINITIONS.get(service_id)
        if not service_def:
            return []

        service_scopes = SERVICE_SCOPES.get(service_id, {})

        # Use default scopes if none specified
        if scope_names is None:
            scope_names = service_def.get("default_scopes", [])

        # Resolve each scope name to its full scope string
        resolved = []
        for name in scope_names:
            if name in service_scopes:
                scope_str = service_scopes[name]["scope"]
                # Handle comma-separated scopes (like Slack)
                if "," in scope_str:
                    resolved.extend(scope_str.split(","))
                elif scope_str:  # Skip empty scopes (like Notion)
                    resolved.append(scope_str)
            else:
                # If not a known short name, assume it's a full scope URL
                resolved.append(name)

        return resolved

    def generate_oauth_url(
        self,
        service_id: str,
        redirect_uri: str,
        state: str | None = None,
        scopes: list[str] | None = None,
    ) -> str | None:
        """Generate OAuth authorization URL for a service.

        Args:
            service_id: The service ID (e.g., "gmail")
            redirect_uri: OAuth callback URL
            state: CSRF protection token (generated if not provided)
            scopes: List of scope names (e.g., ["read", "send"]).
                   If None, uses the service's default scopes.
                   Can also include full scope URLs for custom scopes.

        Returns:
            Authorization URL or None if OAuth not available
        """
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

        # Resolve scope names to full scope strings
        resolved_scopes = self.resolve_scopes(service_id, scopes)
        scope_string = " ".join(resolved_scopes)

        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": scope_string,
            "state": state,
            "access_type": "offline",
            "prompt": "consent",
        }

        from urllib.parse import urlencode
        return f"{provider_config['auth_url']}?{urlencode(params)}"

    async def refresh_service_tokens(
        self,
        agent_id: str,
        service_id: str,
    ) -> bool:
        """Refresh OAuth tokens for a specific service.

        Returns True if tokens were refreshed, False if refresh not needed or failed.
        """
        import httpx

        service_def = SERVICE_DEFINITIONS.get(service_id)
        if not service_def or service_def["type"] != ServiceType.OAUTH2:
            return False

        # Get current credentials
        credentials = await self.get_service_credentials(agent_id, service_id)
        if not credentials or "refresh_token" not in credentials:
            return False

        provider = service_def.get("provider")
        provider_config = OAUTH_PROVIDERS.get(provider)
        if not provider_config or "token_url" not in provider_config:
            return False

        # Get client credentials from settings
        client_id = getattr(settings, f"{provider}_client_id", None)
        client_secret = getattr(settings, f"{provider}_client_secret", None)
        if not client_id or not client_secret:
            return False

        # Refresh tokens
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    provider_config["token_url"],
                    data={
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "refresh_token": credentials["refresh_token"],
                        "grant_type": "refresh_token",
                    },
                )

                if response.status_code != 200:
                    return False

                tokens = response.json()

                # Update credentials with new tokens
                new_credentials = {
                    **credentials,
                    "access_token": tokens.get("access_token"),
                }

                # Some providers issue new refresh tokens
                if "refresh_token" in tokens:
                    new_credentials["refresh_token"] = tokens["refresh_token"]
                if "expires_in" in tokens:
                    new_credentials["expires_in"] = tokens["expires_in"]

                # Store updated credentials
                await self.provision_service(agent_id, service_id, new_credentials)
                return True

        except Exception:
            return False

    async def refresh_all_agent_tokens(
        self,
        agent_id: str,
    ) -> dict[str, Any]:
        """Refresh OAuth tokens for all services of an agent.

        Returns dict with 'refreshed' and 'failed' lists.
        """
        services = await self.get_agent_services(agent_id)
        refreshed = []
        failed = []

        for service in services:
            service_id = service.get("service_id")
            service_def = SERVICE_DEFINITIONS.get(service_id)

            # Only refresh OAuth services
            if service_def and service_def["type"] == ServiceType.OAUTH2:
                try:
                    if await self.refresh_service_tokens(agent_id, service_id):
                        refreshed.append(service_id)
                except Exception:
                    failed.append(service_id)

        return {"refreshed": refreshed, "failed": failed}
