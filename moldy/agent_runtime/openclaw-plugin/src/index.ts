/**
 * Moldy Agent Tools Plugin for OpenClaw
 *
 * Exposes agent management tools to OpenClaw agents, allowing them to
 * create, delete, start, stop, and communicate with other agents.
 */

import { Type, type Static } from "@sinclair/typebox";

// Configuration from environment
const MOLDY_API_URL = process.env.MOLDY_API_URL || "http://orchestrator:8080";
const AGENT_ID = process.env.AGENT_ID || "unknown";

// Tool parameter schemas
const CreateAgentParams = Type.Object({
  name: Type.String({
    description: "Agent name (lowercase, hyphens allowed, e.g., 'research-assistant')",
  }),
  role: Type.String({
    description: "System prompt describing the agent's role and capabilities",
  }),
  model: Type.Optional(
    Type.String({
      description: "The LLM model to use (defaults to claude-3-sonnet)",
    })
  ),
  tools: Type.Optional(
    Type.Array(Type.String(), {
      description: "List of tools to enable (e.g., ['browser', 'code'])",
    })
  ),
  auto_start: Type.Optional(
    Type.Boolean({
      description: "Start the agent automatically after creation (default: true)",
    })
  ),
});

const AgentIdParams = Type.Object({
  agent_id: Type.String({
    description: "The agent ID (UUID) or name",
  }),
});

const DeleteAgentParams = Type.Object({
  agent_id: Type.String({
    description: "The agent ID (UUID) or name to delete",
  }),
  force: Type.Optional(
    Type.Boolean({
      description: "Force deletion even if the agent is running",
    })
  ),
});

const ListAgentsParams = Type.Object({
  status: Type.Optional(
    Type.String({
      description: "Filter by status: all, running, stopped, error",
    })
  ),
});

const SendMessageParams = Type.Object({
  agent_id: Type.String({
    description: "The target agent ID (UUID) or name",
  }),
  message: Type.String({
    description: "The message to send to the agent",
  }),
  timeout: Type.Optional(
    Type.Number({
      description: "Timeout in seconds to wait for response (default: 60)",
    })
  ),
});

/**
 * Make an HTTP request to the Moldy API
 */
async function apiRequest(
  method: string,
  path: string,
  body?: unknown
): Promise<unknown> {
  const url = `${MOLDY_API_URL}${path}`;

  const options: RequestInit = {
    method,
    headers: {
      "Content-Type": "application/json",
      "X-Agent-ID": AGENT_ID,
    },
  };

  if (body && method !== "GET") {
    options.body = JSON.stringify(body);
  }

  const response = await fetch(url, options);

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`API error (${response.status}): ${errorText}`);
  }

  const text = await response.text();
  if (!text) {
    return { success: true };
  }

  return JSON.parse(text);
}

// Type definitions for the plugin API (minimal subset)
interface ToolContext {
  config: unknown;
  sessionKey?: string;
}

interface Tool {
  name: string;
  description: string;
  parameters: unknown;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  execute: (args: any) => Promise<unknown>;
}

interface OpenClawPluginApi {
  registerTool: (
    factory: (ctx: ToolContext) => Tool | Tool[] | null,
    options?: { names?: string[]; optional?: boolean }
  ) => void;
}

/**
 * Create all agent management tools
 */
function createAgentManagementTools(): Tool[] {
  return [
    {
      name: "create_agent",
      description:
        "Create a new AI agent in the Moldy system. The agent will be started in a container and can communicate via channels.",
      parameters: CreateAgentParams,
      async execute(args) {
        const { name, role, model, tools, auto_start } = args as Static<typeof CreateAgentParams>;
        const result = await apiRequest("POST", "/agents", {
          name,
          role,
          model: model || "claude-3-sonnet",
          tools: tools || [],
          auto_start: auto_start !== false,
        });
        return result;
      },
    },
    {
      name: "delete_agent",
      description:
        "Remove an agent from the Moldy system. This will stop the agent's container and delete its configuration.",
      parameters: DeleteAgentParams,
      async execute(args) {
        const { agent_id, force } = args as Static<typeof DeleteAgentParams>;
        const path = force
          ? `/agents/${agent_id}?force=true`
          : `/agents/${agent_id}`;
        const result = await apiRequest("DELETE", path);
        return result;
      },
    },
    {
      name: "list_agents",
      description: "List all agents in the Moldy system with their current status.",
      parameters: ListAgentsParams,
      async execute(args) {
        const { status } = args as Static<typeof ListAgentsParams>;
        const path =
          status && status !== "all"
            ? `/agents?status=${status}`
            : "/agents";
        const result = await apiRequest("GET", path);
        return result;
      },
    },
    {
      name: "get_agent",
      description: "Get detailed information about a specific agent.",
      parameters: AgentIdParams,
      async execute(args) {
        const { agent_id } = args as Static<typeof AgentIdParams>;
        const result = await apiRequest("GET", `/agents/${agent_id}`);
        return result;
      },
    },
    {
      name: "start_agent",
      description: "Start a stopped agent.",
      parameters: AgentIdParams,
      async execute(args) {
        const { agent_id } = args as Static<typeof AgentIdParams>;
        const result = await apiRequest("POST", `/agents/${agent_id}/start`);
        return result;
      },
    },
    {
      name: "stop_agent",
      description: "Stop a running agent gracefully.",
      parameters: AgentIdParams,
      async execute(args) {
        const { agent_id } = args as Static<typeof AgentIdParams>;
        const result = await apiRequest("POST", `/agents/${agent_id}/stop`);
        return result;
      },
    },
    {
      name: "send_message_to_agent",
      description: "Send a message to another agent and wait for a response.",
      parameters: SendMessageParams,
      async execute(args) {
        const { agent_id, message, timeout } = args as Static<typeof SendMessageParams>;
        const result = await apiRequest("POST", `/agents/${agent_id}/message`, {
          content: message,
          timeout: timeout || 60,
        });
        return result;
      },
    },
  ];
}

/**
 * Moldy Agent Tools Plugin
 */
const moldyAgentToolsPlugin = {
  id: "moldy-agent-tools",
  name: "Moldy Agent Tools",
  description: "Agent management tools for the Moldy orchestration system",
  kind: "tools",

  register(api: OpenClawPluginApi) {
    api.registerTool(
      () => createAgentManagementTools(),
      {
        names: [
          "create_agent",
          "delete_agent",
          "list_agents",
          "get_agent",
          "start_agent",
          "stop_agent",
          "send_message_to_agent",
        ],
      }
    );
  },
};

export default moldyAgentToolsPlugin;
