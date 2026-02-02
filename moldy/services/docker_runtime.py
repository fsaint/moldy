"""Docker runtime service - manages agent containers."""

import asyncio
from typing import Any

import docker
from docker.errors import ContainerError, ImageNotFound, NotFound
from docker.types import LogConfig, Ulimit

from moldy.core.config import settings
from moldy.core.exceptions import ContainerError as MoldyContainerError
from moldy.core.exceptions import ContainerNotFoundError
from moldy.db.models import Agent


class DockerRuntime:
    """Service for managing Docker containers for agents."""

    def __init__(self):
        self._client: docker.DockerClient | None = None

    @property
    def client(self) -> docker.DockerClient:
        """Get Docker client."""
        if self._client is None:
            self._client = docker.from_env()
        return self._client

    def _get_container_name(self, agent: Agent) -> str:
        """Get container name for an agent."""
        return f"moldy-agent-{agent.name}"

    async def create_agent_container(self, agent: Agent) -> str:
        """Create and start a container for an agent."""
        container_name = self._get_container_name(agent)

        # Check if container already exists
        try:
            existing = self.client.containers.get(container_name)
            if existing.status == "running":
                return existing.id
            # Remove stopped container
            existing.remove(force=True)
        except NotFound:
            pass

        # Convert model name to OpenClaw format (provider/model)
        model = agent.model or settings.default_model
        if "/" not in model:
            # Add provider prefix based on model name
            if model.startswith("claude"):
                model = f"anthropic/{model}"
            elif model.startswith("gpt"):
                model = f"openai/{model}"

        # Get provisioned service credentials
        service_env = await self._get_service_environment(agent.id)

        # Container configuration with security hardening
        container_config = {
            "image": settings.agent_image,
            "name": container_name,
            "detach": True,
            "environment": {
                # Moldy agent identification
                "AGENT_ID": agent.id,
                "AGENT_NAME": agent.name,
                "AGENT_ROLE": agent.role,
                "AGENT_TOOLS": ",".join(agent.tools),
                "AGENT_MODEL": model,
                # Connection settings
                "REDIS_URL": settings.redis_url,
                "ORCHESTRATOR_URL": f"http://orchestrator:{settings.api_port}",
                "GATEWAY_PORT": "18789",
                # LLM API keys
                "ANTHROPIC_API_KEY": settings.anthropic_api_key or "",
                "OPENAI_API_KEY": settings.openai_api_key or "",
                # OpenClaw settings
                "OPENCLAW_HOME": "/home/agent/.openclaw",
                "NODE_ENV": "production",
                # Provisioned service credentials
                **service_env,
            },
            "labels": {
                "moldy.agent.id": agent.id,
                "moldy.agent.name": agent.name,
                "moldy.managed": "true",
            },
            # Security hardening
            "read_only": True,  # Read-only root filesystem
            "privileged": False,  # No privileged mode
            "cap_drop": ["ALL"],  # Drop all capabilities
            "security_opt": ["no-new-privileges:true"],  # Prevent privilege escalation
            # Resource limits
            "mem_limit": settings.container_memory_limit,
            "cpu_period": 100000,
            "cpu_quota": int(settings.container_cpu_limit * 100000),
            # Networking
            "network": settings.docker_network,
            # Logging
            "log_config": LogConfig(
                type="json-file",
                config={"max-size": "10m", "max-file": "3"},
            ),
            # Ulimits
            "ulimits": [
                Ulimit(name="nofile", soft=1024, hard=2048),
                Ulimit(name="nproc", soft=100, hard=200),
            ],
            # Tmpfs for writable areas
            "tmpfs": {
                "/tmp": "size=100M,mode=1777",
                "/agent/workspace": "size=200M,mode=1777",
            },
        }

        try:
            # Run container creation in thread pool
            loop = asyncio.get_event_loop()
            container = await loop.run_in_executor(
                None,
                lambda: self.client.containers.run(**container_config),
            )
            return container.id
        except ImageNotFound:
            raise MoldyContainerError(
                f"Agent image '{settings.agent_image}' not found. Run 'docker build' first."
            )
        except ContainerError as e:
            raise MoldyContainerError(f"Failed to create container: {e}")

    async def stop_container(self, container_id: str, timeout: int = 10) -> None:
        """Stop a container gracefully."""
        try:
            loop = asyncio.get_event_loop()
            container = await loop.run_in_executor(
                None,
                lambda: self.client.containers.get(container_id),
            )
            await loop.run_in_executor(
                None,
                lambda: container.stop(timeout=timeout),
            )
        except NotFound:
            raise ContainerNotFoundError(container_id)

    async def kill_container(self, container_id: str) -> None:
        """Force kill a container immediately."""
        try:
            loop = asyncio.get_event_loop()
            container = await loop.run_in_executor(
                None,
                lambda: self.client.containers.get(container_id),
            )
            await loop.run_in_executor(None, container.kill)
        except NotFound:
            raise ContainerNotFoundError(container_id)

    async def restart_container(self, container_id: str, timeout: int = 10) -> None:
        """Restart a container."""
        try:
            loop = asyncio.get_event_loop()
            container = await loop.run_in_executor(
                None,
                lambda: self.client.containers.get(container_id),
            )
            await loop.run_in_executor(
                None,
                lambda: container.restart(timeout=timeout),
            )
        except NotFound:
            raise ContainerNotFoundError(container_id)

    async def get_container_status(self, container_id: str) -> dict[str, Any]:
        """Get container status and health info."""
        try:
            loop = asyncio.get_event_loop()
            container = await loop.run_in_executor(
                None,
                lambda: self.client.containers.get(container_id),
            )
            container.reload()

            return {
                "id": container.id,
                "name": container.name,
                "status": container.status,
                "health": container.attrs.get("State", {}).get("Health", {}).get("Status"),
                "started_at": container.attrs.get("State", {}).get("StartedAt"),
                "finished_at": container.attrs.get("State", {}).get("FinishedAt"),
            }
        except NotFound:
            raise ContainerNotFoundError(container_id)

    async def get_container_logs(
        self,
        container_id: str,
        tail: int = 100,
        follow: bool = False,
    ) -> str | Any:
        """Get container logs."""
        try:
            loop = asyncio.get_event_loop()
            container = await loop.run_in_executor(
                None,
                lambda: self.client.containers.get(container_id),
            )

            if follow:
                return container.logs(stream=True, follow=True, tail=tail)
            else:
                logs = await loop.run_in_executor(
                    None,
                    lambda: container.logs(tail=tail, timestamps=True),
                )
                return logs.decode("utf-8")
        except NotFound:
            raise ContainerNotFoundError(container_id)

    async def list_agent_containers(self) -> list[dict[str, Any]]:
        """List all Moldy agent containers."""
        loop = asyncio.get_event_loop()
        containers = await loop.run_in_executor(
            None,
            lambda: self.client.containers.list(
                all=True,
                filters={"label": "moldy.managed=true"},
            ),
        )

        return [
            {
                "id": c.id,
                "name": c.name,
                "status": c.status,
                "agent_id": c.labels.get("moldy.agent.id"),
                "agent_name": c.labels.get("moldy.agent.name"),
            }
            for c in containers
        ]

    async def cleanup_stopped_containers(self) -> int:
        """Remove all stopped Moldy containers."""
        loop = asyncio.get_event_loop()
        containers = await loop.run_in_executor(
            None,
            lambda: self.client.containers.list(
                all=True,
                filters={
                    "label": "moldy.managed=true",
                    "status": "exited",
                },
            ),
        )

        count = 0
        for container in containers:
            await loop.run_in_executor(None, lambda: container.remove(force=True))
            count += 1

        return count

    async def _get_service_environment(self, agent_id: str) -> dict[str, str]:
        """Get environment variables for provisioned services.

        This injects service credentials into the container environment
        so the OpenClaw agent can access them.
        """
        from moldy.services.service_registry import ServiceRegistry

        registry = ServiceRegistry()
        credentials = await registry.get_all_agent_credentials(agent_id)

        env = {}

        # Map service credentials to environment variables
        service_env_mapping = {
            # Google services
            "gmail": {
                "access_token": "GOOGLE_ACCESS_TOKEN",
                "refresh_token": "GOOGLE_REFRESH_TOKEN",
            },
            "google_drive": {
                "access_token": "GOOGLE_ACCESS_TOKEN",
                "refresh_token": "GOOGLE_REFRESH_TOKEN",
            },
            "google_calendar": {
                "access_token": "GOOGLE_ACCESS_TOKEN",
                "refresh_token": "GOOGLE_REFRESH_TOKEN",
            },
            # Communication channels
            "slack": {
                "access_token": "SLACK_TOKEN",
                "bot_token": "SLACK_BOT_TOKEN",
            },
            "discord": {
                "api_key": "DISCORD_BOT_TOKEN",
                "bot_token": "DISCORD_BOT_TOKEN",
            },
            "telegram": {
                "api_key": "TELEGRAM_BOT_TOKEN",
                "bot_token": "TELEGRAM_BOT_TOKEN",
            },
            # Other services
            "github": {
                "access_token": "GITHUB_TOKEN",
            },
            "notion": {
                "access_token": "NOTION_TOKEN",
            },
            "linear": {
                "api_key": "LINEAR_API_KEY",
            },
        }

        # Also track which services are enabled
        enabled_services = []

        for service_id, creds in credentials.items():
            enabled_services.append(service_id)
            mapping = service_env_mapping.get(service_id, {})

            for cred_key, env_key in mapping.items():
                if cred_key in creds:
                    env[env_key] = creds[cred_key]

            # For any unmapped credentials, use a generic format
            for cred_key, value in creds.items():
                if cred_key not in mapping:
                    generic_key = f"{service_id.upper()}_{cred_key.upper()}"
                    env[generic_key] = str(value)

        # Tell the agent which services are available
        if enabled_services:
            env["AGENT_SERVICES"] = ",".join(enabled_services)

        return env

    async def verify_hardening(self, container_id: str) -> dict[str, bool]:
        """Verify container security hardening."""
        try:
            loop = asyncio.get_event_loop()
            container = await loop.run_in_executor(
                None,
                lambda: self.client.containers.get(container_id),
            )
            container.reload()

            host_config = container.attrs.get("HostConfig", {})

            return {
                "read_only_rootfs": host_config.get("ReadonlyRootfs", False),
                "privileged_disabled": not host_config.get("Privileged", True),
                "capabilities_dropped": "ALL" in (host_config.get("CapDrop") or []),
                "memory_limited": host_config.get("Memory", 0) > 0,
                "cpu_limited": host_config.get("CpuQuota", 0) > 0,
            }
        except NotFound:
            raise ContainerNotFoundError(container_id)
