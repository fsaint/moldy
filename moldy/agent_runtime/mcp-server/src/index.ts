/**
 * Moldy MCP Server
 *
 * Exposes agent management tools to OpenClaw agents via the Model Context Protocol.
 * This allows agents (like an HR agent) to create, delete, and list other agents.
 */

import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import {
  CallToolRequestSchema,
  ListToolsRequestSchema,
  Tool,
} from "@modelcontextprotocol/sdk/types.js";

// Configuration from environment
const MOLDY_API_URL = process.env.MOLDY_API_URL || "http://orchestrator:8080";
const AGENT_ID = process.env.AGENT_ID || "unknown";

// Tool definitions
const TOOLS: Tool[] = [
  {
    name: "create_agent",
    description:
      "Create a new AI agent in the Moldy system. The agent will be started in a container and can communicate via channels.",
    inputSchema: {
      type: "object",
      properties: {
        name: {
          type: "string",
          description:
            "Agent name (lowercase, hyphens allowed, e.g., 'research-assistant')",
        },
        role: {
          type: "string",
          description:
            "System prompt describing the agent's role and capabilities",
        },
        model: {
          type: "string",
          enum: [
            "claude-3-opus",
            "claude-3-sonnet",
            "claude-3-haiku",
            "gpt-4",
            "gpt-4-turbo",
          ],
          description: "The LLM model to use (defaults to claude-3-sonnet)",
        },
        tools: {
          type: "array",
          items: { type: "string" },
          description:
            "List of tools to enable for the agent (e.g., ['browser', 'code'])",
        },
        auto_start: {
          type: "boolean",
          description:
            "Whether to start the agent automatically after creation (default: true)",
        },
      },
      required: ["name", "role"],
    },
  },
  {
    name: "delete_agent",
    description:
      "Remove an agent from the Moldy system. This will stop the agent's container and delete its configuration.",
    inputSchema: {
      type: "object",
      properties: {
        agent_id: {
          type: "string",
          description: "The agent ID (UUID) or name to delete",
        },
        force: {
          type: "boolean",
          description:
            "Force deletion even if the agent is running (default: false)",
        },
      },
      required: ["agent_id"],
    },
  },
  {
    name: "list_agents",
    description:
      "List all agents in the Moldy system with their current status.",
    inputSchema: {
      type: "object",
      properties: {
        status: {
          type: "string",
          enum: ["all", "running", "stopped", "error"],
          description: "Filter by agent status (default: all)",
        },
      },
    },
  },
  {
    name: "get_agent",
    description: "Get detailed information about a specific agent.",
    inputSchema: {
      type: "object",
      properties: {
        agent_id: {
          type: "string",
          description: "The agent ID (UUID) or name",
        },
      },
      required: ["agent_id"],
    },
  },
  {
    name: "start_agent",
    description: "Start a stopped agent.",
    inputSchema: {
      type: "object",
      properties: {
        agent_id: {
          type: "string",
          description: "The agent ID (UUID) or name to start",
        },
      },
      required: ["agent_id"],
    },
  },
  {
    name: "stop_agent",
    description: "Stop a running agent gracefully.",
    inputSchema: {
      type: "object",
      properties: {
        agent_id: {
          type: "string",
          description: "The agent ID (UUID) or name to stop",
        },
      },
      required: ["agent_id"],
    },
  },
  {
    name: "send_message",
    description: "Send a message to another agent and wait for a response.",
    inputSchema: {
      type: "object",
      properties: {
        agent_id: {
          type: "string",
          description: "The target agent ID (UUID) or name",
        },
        message: {
          type: "string",
          description: "The message to send to the agent",
        },
        timeout: {
          type: "number",
          description: "Timeout in seconds to wait for response (default: 60)",
        },
      },
      required: ["agent_id", "message"],
    },
  },
];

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

  // Handle empty responses
  const text = await response.text();
  if (!text) {
    return { success: true };
  }

  return JSON.parse(text);
}

/**
 * Handle tool execution
 */
async function executeTool(
  name: string,
  args: Record<string, unknown>
): Promise<string> {
  switch (name) {
    case "create_agent": {
      const result = await apiRequest("POST", "/agents", {
        name: args.name,
        role: args.role,
        model: args.model || "claude-3-sonnet",
        tools: args.tools || [],
        auto_start: args.auto_start !== false,
      });
      return JSON.stringify(result, null, 2);
    }

    case "delete_agent": {
      const agentId = args.agent_id as string;
      const force = args.force as boolean;
      const path = force
        ? `/agents/${agentId}?force=true`
        : `/agents/${agentId}`;
      const result = await apiRequest("DELETE", path);
      return JSON.stringify(result, null, 2);
    }

    case "list_agents": {
      const status = args.status as string;
      const path = status && status !== "all" ? `/agents?status=${status}` : "/agents";
      const result = await apiRequest("GET", path);
      return JSON.stringify(result, null, 2);
    }

    case "get_agent": {
      const agentId = args.agent_id as string;
      const result = await apiRequest("GET", `/agents/${agentId}`);
      return JSON.stringify(result, null, 2);
    }

    case "start_agent": {
      const agentId = args.agent_id as string;
      const result = await apiRequest("POST", `/agents/${agentId}/start`);
      return JSON.stringify(result, null, 2);
    }

    case "stop_agent": {
      const agentId = args.agent_id as string;
      const result = await apiRequest("POST", `/agents/${agentId}/stop`);
      return JSON.stringify(result, null, 2);
    }

    case "send_message": {
      const agentId = args.agent_id as string;
      const message = args.message as string;
      const timeout = (args.timeout as number) || 60;
      const result = await apiRequest("POST", `/agents/${agentId}/message`, {
        content: message,
        timeout,
      });
      return JSON.stringify(result, null, 2);
    }

    default:
      throw new Error(`Unknown tool: ${name}`);
  }
}

/**
 * Main server setup
 */
async function main(): Promise<void> {
  const server = new Server(
    {
      name: "moldy-agent-tools",
      version: "1.0.0",
    },
    {
      capabilities: {
        tools: {},
      },
    }
  );

  // Handle tool listing
  server.setRequestHandler(ListToolsRequestSchema, async () => ({
    tools: TOOLS,
  }));

  // Handle tool execution
  server.setRequestHandler(CallToolRequestSchema, async (request) => {
    const { name, arguments: args } = request.params;

    try {
      const result = await executeTool(name, (args as Record<string, unknown>) || {});
      return {
        content: [
          {
            type: "text",
            text: result,
          },
        ],
      };
    } catch (error) {
      const errorMessage =
        error instanceof Error ? error.message : "Unknown error";
      return {
        content: [
          {
            type: "text",
            text: `Error: ${errorMessage}`,
          },
        ],
        isError: true,
      };
    }
  });

  // Connect via stdio transport
  const transport = new StdioServerTransport();
  await server.connect(transport);

  console.error("[MCP Server] Moldy agent tools server started");
  console.error(`[MCP Server] API URL: ${MOLDY_API_URL}`);
  console.error(`[MCP Server] Agent ID: ${AGENT_ID}`);
}

// Start server
main().catch((error) => {
  console.error("[MCP Server] Fatal error:", error);
  process.exit(1);
});
