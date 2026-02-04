"""Docker runtime service - manages agent containers."""

import asyncio
import json
import os
import shutil
import stat
import tempfile
from pathlib import Path
from typing import Any

import docker
from docker.errors import ContainerError, ImageNotFound, NotFound
from docker.types import LogConfig, Ulimit

from moldy.core.config import settings
from moldy.core.exceptions import ContainerError as MoldyContainerError
from moldy.core.exceptions import ContainerNotFoundError
from moldy.db.models import Agent

# Base directory for agent secrets (tmpfs recommended in production)
SECRETS_BASE_DIR = Path(os.environ.get("MOLDY_SECRETS_DIR", "/tmp/moldy-secrets"))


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

        # Set up secure credential files instead of environment variables
        secrets_dir, service_env = await self._prepare_secrets(agent.id)

        # Build volume mounts
        volumes = {}
        if secrets_dir:
            volumes[str(secrets_dir)] = {
                "bind": "/run/secrets",
                "mode": "ro",  # Read-only mount
            }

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
                "MOLDY_API_URL": f"http://orchestrator:{settings.api_port}",
                "GATEWAY_PORT": "18789",
                # LLM API keys (still as env vars for now - handled by OpenClaw)
                "ANTHROPIC_API_KEY": settings.anthropic_api_key or "",
                "OPENAI_API_KEY": settings.openai_api_key or "",
                # OpenClaw settings
                "OPENCLAW_HOME": "/home/node/.openclaw",
                "NODE_ENV": "production",
                # Service credential file paths (not the credentials themselves)
                **service_env,
            },
            "labels": {
                "moldy.agent.id": agent.id,
                "moldy.agent.name": agent.name,
                "moldy.managed": "true",
            },
            # Volume mounts for secrets
            "volumes": volumes,
            # Security hardening
            # Note: read_only disabled for OpenClaw which needs to write config
            "read_only": False,  # TODO: Re-enable with proper volume mounts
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
            # Clean up secrets on failure
            if secrets_dir and secrets_dir.exists():
                shutil.rmtree(secrets_dir, ignore_errors=True)
            raise MoldyContainerError(f"Failed to create container: {e}")

    async def stop_container(self, container_id: str, timeout: int = 10) -> None:
        """Stop a container gracefully."""
        try:
            loop = asyncio.get_event_loop()
            container = await loop.run_in_executor(
                None,
                lambda: self.client.containers.get(container_id),
            )

            # Get agent ID from labels for secret cleanup
            agent_id = container.labels.get("moldy.agent.id")

            await loop.run_in_executor(
                None,
                lambda: container.stop(timeout=timeout),
            )

            # Clean up secret files after container stops
            if agent_id:
                await self._cleanup_secrets(agent_id)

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

    async def _prepare_secrets(self, agent_id: str) -> tuple[Path | None, dict[str, str]]:
        """Prepare secure credential files for an agent container.

        Instead of passing credentials as environment variables, we write them
        to files in a tmpfs directory that gets mounted read-only into the container.

        Returns:
            Tuple of (secrets_directory, environment_variables)
            The environment variables contain paths to secret files, not the secrets themselves.
        """
        from moldy.services.service_registry import ServiceRegistry

        registry = ServiceRegistry()
        credentials = await registry.get_all_agent_credentials(agent_id)

        if not credentials:
            return None, {}

        # Create secrets directory for this agent
        secrets_dir = SECRETS_BASE_DIR / agent_id
        secrets_dir.mkdir(parents=True, exist_ok=True)
        # Restrict access to owner only
        os.chmod(secrets_dir, stat.S_IRWXU)

        env = {}
        enabled_services = []

        # Mapping of service credentials to file names and env var names
        service_file_mapping = {
            # Google services (all share the same token files)
            "gmail": {"token_file": "google_token", "env_prefix": "GOOGLE"},
            "google_drive": {"token_file": "google_token", "env_prefix": "GOOGLE"},
            "google_calendar": {"token_file": "google_token", "env_prefix": "GOOGLE"},
            # Communication channels
            "slack": {"token_file": "slack_token", "env_prefix": "SLACK"},
            "discord": {"token_file": "discord_token", "env_prefix": "DISCORD"},
            "telegram": {"token_file": "telegram_token", "env_prefix": "TELEGRAM"},
            # Other services
            "github": {"token_file": "github_token", "env_prefix": "GITHUB"},
            "notion": {"token_file": "notion_token", "env_prefix": "NOTION"},
            "linear": {"token_file": "linear_token", "env_prefix": "LINEAR"},
        }

        written_files = set()

        for service_id, creds in credentials.items():
            enabled_services.append(service_id)
            mapping = service_file_mapping.get(service_id, {
                "token_file": f"{service_id}_token",
                "env_prefix": service_id.upper(),
            })

            token_file = mapping["token_file"]
            env_prefix = mapping["env_prefix"]

            # Only write each file once (Google services share the same file)
            if token_file not in written_files:
                secret_path = secrets_dir / token_file
                # Write credentials as JSON
                with open(secret_path, "w") as f:
                    json.dump(creds, f)
                # Make file read-only
                os.chmod(secret_path, stat.S_IRUSR)
                written_files.add(token_file)

            # Set environment variable pointing to the secret file
            env[f"{env_prefix}_TOKEN_FILE"] = f"/run/secrets/{token_file}"

        # Tell the agent which services are available
        if enabled_services:
            env["AGENT_SERVICES"] = ",".join(enabled_services)

        return secrets_dir, env

    async def _cleanup_secrets(self, agent_id: str) -> None:
        """Clean up secret files for an agent."""
        secrets_dir = SECRETS_BASE_DIR / agent_id
        if secrets_dir.exists():
            shutil.rmtree(secrets_dir, ignore_errors=True)

    async def _get_service_environment(self, agent_id: str) -> dict[str, str]:
        """Get environment variables for provisioned services.

        DEPRECATED: Use _prepare_secrets() instead for secure credential handling.
        This method is kept for backwards compatibility but now returns empty dict.
        Credentials are mounted as files, not passed as environment variables.
        """
        # Return empty - credentials are now handled via _prepare_secrets()
        return {}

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
