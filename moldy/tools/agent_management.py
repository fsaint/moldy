"""Agent management tool - allows agents to manage other agents."""

from typing import Any

from moldy.tools.base import BaseTool, ToolRegistry


@ToolRegistry.register
class AgentManagementTool(BaseTool):
    """Tool for managing agents - create, configure, start, stop, delete."""

    @property
    def name(self) -> str:
        return "agent_management"

    @property
    def description(self) -> str:
        return """Manage agents in the Moldy system. You can:
- list: List all agents and their status
- create: Create a new agent with a name, role, and optional configuration
- update: Update an existing agent's configuration
- start: Start an agent's container
- stop: Stop an agent's container
- delete: Delete an agent

Use this tool to build and manage your team of AI agents."""

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["list", "create", "update", "start", "stop", "delete"],
                    "description": "The action to perform",
                },
                "agent_name": {
                    "type": "string",
                    "description": "Name of the agent (required for create, update, start, stop, delete)",
                },
                "role": {
                    "type": "string",
                    "description": "The agent's role/purpose (required for create, optional for update)",
                },
                "tools": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of tool names the agent can use",
                },
                "model": {
                    "type": "string",
                    "description": "LLM model to use (e.g., claude-sonnet-4-20250514)",
                },
                "auto_start": {
                    "type": "boolean",
                    "description": "Whether the agent should auto-start when the system starts",
                },
                "channels": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Channels the agent belongs to (default: ['general'])",
                },
                "services": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "service_id": {"type": "string"},
                            "credentials": {"type": "object"},
                        },
                    },
                    "description": "Services to provision with credentials",
                },
            },
            "required": ["action"],
        }

    async def execute(self, **kwargs: Any) -> dict[str, Any]:
        """Execute agent management action."""
        from moldy.services.agent_registry import AgentRegistry

        action = kwargs.get("action")
        agent_name = kwargs.get("agent_name")
        registry = AgentRegistry()

        try:
            if action == "list":
                return await self._list_agents(registry)
            elif action == "create":
                return await self._create_agent(registry, kwargs)
            elif action == "update":
                return await self._update_agent(registry, agent_name, kwargs)
            elif action == "start":
                return await self._start_agent(registry, agent_name)
            elif action == "stop":
                return await self._stop_agent(registry, agent_name)
            elif action == "delete":
                return await self._delete_agent(registry, agent_name)
            else:
                return {"success": False, "error": f"Unknown action: {action}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def _list_agents(self, registry) -> dict[str, Any]:
        """List all agents."""
        agents = await registry.list_agents()
        return {
            "success": True,
            "agents": [
                {
                    "name": a.name,
                    "status": a.status,
                    "role": a.role,
                    "tools": a.tools,
                    "auto_start": a.auto_start,
                    "channels": a.config.get("channels", ["general"]),
                }
                for a in agents
            ],
        }

    async def _create_agent(self, registry, params: dict) -> dict[str, Any]:
        """Create a new agent."""
        name = params.get("agent_name")
        role = params.get("role")

        if not name:
            return {"success": False, "error": "agent_name is required"}
        if not role:
            return {"success": False, "error": "role is required"}

        agent = await registry.create_agent(
            name=name,
            role=role,
            tools=params.get("tools", []),
            model=params.get("model"),
            auto_start=params.get("auto_start", False),
            channels=params.get("channels", ["general"]),
        )

        # Provision services if provided
        provisioned = await self._provision_services(agent.id, params.get("services"))

        result = {
            "success": True,
            "message": f"Agent '{name}' created successfully",
            "agent": {
                "id": agent.id,
                "name": agent.name,
                "status": agent.status,
                "role": agent.role,
            },
        }
        if provisioned:
            result["services"] = provisioned
        return result

    async def _update_agent(self, registry, name: str, params: dict) -> dict[str, Any]:
        """Update an existing agent."""
        if not name:
            return {"success": False, "error": "agent_name is required"}

        update_kwargs = {}
        if "role" in params and params["role"]:
            update_kwargs["role"] = params["role"]
        if "tools" in params:
            update_kwargs["tools"] = params["tools"]
        if "model" in params:
            update_kwargs["model"] = params["model"]
        if "auto_start" in params:
            update_kwargs["auto_start"] = params["auto_start"]
        if "channels" in params:
            update_kwargs["channels"] = params["channels"]

        agent = await registry.update_agent(name, **update_kwargs)

        # Provision services if provided
        provisioned = await self._provision_services(agent.id, params.get("services"))

        result = {
            "success": True,
            "message": f"Agent '{name}' updated successfully",
            "agent": {
                "name": agent.name,
                "status": agent.status,
                "role": agent.role,
            },
        }
        if provisioned:
            result["services"] = provisioned
        return result

    async def _provision_services(
        self, agent_id: str, services: list[dict] | None
    ) -> list[dict[str, Any]]:
        """Provision services for an agent.

        Args:
            agent_id: The agent's ID
            services: List of {"service_id": str, "credentials": dict}

        Returns:
            List of provisioned service results
        """
        if not services:
            return []

        from moldy.services.service_registry import ServiceRegistry

        registry = ServiceRegistry()
        provisioned = []
        for svc in services:
            service_id = svc.get("service_id")
            credentials = svc.get("credentials", {})
            if service_id:
                result = await registry.provision_service(agent_id, service_id, credentials)
                provisioned.append(result)
        return provisioned

    async def _start_agent(self, registry, name: str) -> dict[str, Any]:
        """Start an agent."""
        if not name:
            return {"success": False, "error": "agent_name is required"}

        agent = await registry.start_agent(name)
        return {
            "success": True,
            "message": f"Agent '{name}' started successfully",
            "agent": {
                "name": agent.name,
                "status": agent.status,
                "container_id": agent.container_id,
            },
        }

    async def _stop_agent(self, registry, name: str) -> dict[str, Any]:
        """Stop an agent."""
        if not name:
            return {"success": False, "error": "agent_name is required"}

        agent = await registry.stop_agent(name)
        return {
            "success": True,
            "message": f"Agent '{name}' stopped successfully",
            "agent": {
                "name": agent.name,
                "status": agent.status,
            },
        }

    async def _delete_agent(self, registry, name: str) -> dict[str, Any]:
        """Delete an agent."""
        if not name:
            return {"success": False, "error": "agent_name is required"}

        await registry.delete_agent(name)
        return {
            "success": True,
            "message": f"Agent '{name}' deleted successfully",
        }
