"""API client for CLI commands."""

from typing import Any

import httpx

from moldy.cli.auth import load_token
from moldy.core.config import settings


class APIClient:
    """HTTP client for communicating with the Moldy API."""

    def __init__(self, base_url: str | None = None):
        self.base_url = base_url or f"http://{settings.api_host}:{settings.api_port}"
        self._token: str | None = None

    @property
    def token(self) -> str | None:
        if self._token is None:
            self._token = load_token()
        return self._token

    def _get_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _request(
        self,
        method: str,
        path: str,
        **kwargs: Any,
    ) -> Any:
        """Make an HTTP request to the API."""
        url = f"{self.base_url}{path}"
        headers = self._get_headers()

        with httpx.Client() as client:
            response = client.request(method, url, headers=headers, **kwargs)
            response.raise_for_status()

            if response.status_code == 204:
                return None
            return response.json()

    # Agent endpoints
    def create_agent(
        self,
        name: str,
        role: str,
        tools: list[str] | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        """Create a new agent."""
        data = {"name": name, "role": role}
        if tools:
            data["tools"] = tools
        if model:
            data["model"] = model
        return self._request("POST", "/agents", json=data)

    def list_agents(self, status: str | None = None) -> list[dict[str, Any]]:
        """List all agents."""
        params = {}
        if status:
            params["status"] = status
        return self._request("GET", "/agents", params=params)

    def get_agent(self, agent_id: str) -> dict[str, Any]:
        """Get agent details."""
        return self._request("GET", f"/agents/{agent_id}")

    def update_agent(
        self,
        agent_id: str,
        role: str | None = None,
        tools: list[str] | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        """Update an existing agent."""
        data: dict[str, Any] = {}
        if role is not None:
            data["role"] = role
        if tools is not None:
            data["tools"] = tools
        if model is not None:
            data["model"] = model
        return self._request("PATCH", f"/agents/{agent_id}", json=data)

    def delete_agent(self, agent_id: str) -> None:
        """Delete an agent."""
        self._request("DELETE", f"/agents/{agent_id}")

    def start_agent(self, agent_id: str) -> dict[str, Any]:
        """Start an agent."""
        return self._request("POST", f"/agents/{agent_id}/start")

    def stop_agent(self, agent_id: str) -> dict[str, Any]:
        """Stop an agent."""
        return self._request("POST", f"/agents/{agent_id}/stop")

    def restart_agent(self, agent_id: str) -> dict[str, Any]:
        """Restart an agent."""
        return self._request("POST", f"/agents/{agent_id}/restart")

    def kill_agent(self, agent_id: str) -> dict[str, Any]:
        """Emergency kill an agent."""
        return self._request("POST", f"/agents/{agent_id}/kill")

    def provision_service(
        self,
        agent_id: str,
        service_id: str,
        credentials: dict[str, Any],
    ) -> dict[str, Any]:
        """Provision a service for an agent."""
        return self._request(
            "POST",
            f"/agents/{agent_id}/services",
            json={"service_id": service_id, "credentials": credentials},
        )

    # Message endpoints
    def send_message(self, agent_id: str, text: str) -> dict[str, Any]:
        """Send a message to an agent."""
        return self._request("POST", f"/agents/{agent_id}/message", json={"text": text})

    # Security endpoints
    def get_security_status(self) -> dict[str, Any]:
        """Get security agent status."""
        return self._request("GET", "/security/status")

    def get_security_logs(
        self,
        limit: int = 50,
        level: str | None = None,
        agent_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Get security audit logs."""
        params = {"limit": limit}
        if level:
            params["level"] = level
        if agent_id:
            params["agent_id"] = agent_id
        return self._request("GET", "/security/logs", params=params)

    def get_security_rules(self) -> list[dict[str, Any]]:
        """Get security rules."""
        return self._request("GET", "/security/rules")

    # Health endpoint
    def health_check(self) -> dict[str, Any]:
        """Check API health."""
        return self._request("GET", "/health")
