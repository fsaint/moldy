#!/bin/bash
# OpenClaw Agent Bootstrap Script
# This script initializes and runs an OpenClaw agent inside a Moldy container

set -e

echo "=== Moldy Agent Bootstrap ==="
echo "Agent ID: ${AGENT_ID}"
echo "Agent Name: ${AGENT_NAME}"
echo "Agent Role: ${AGENT_ROLE}"

# Setup OpenClaw configuration
CONFIG_DIR="${OPENCLAW_HOME:-/home/agent/.openclaw}"
mkdir -p "$CONFIG_DIR"

# Generate OpenClaw configuration from environment variables
cat > "$CONFIG_DIR/openclaw.json" << EOF
{
  "agent": {
    "model": "${AGENT_MODEL:-anthropic/claude-sonnet-4-20250514}",
    "systemPrompt": "You are an AI agent named ${AGENT_NAME}.\n\nYour role: ${AGENT_ROLE}\n\nYou have access to the following tools: ${AGENT_TOOLS}\n\nGuidelines:\n- Be helpful and complete tasks as requested\n- Use tools when necessary to accomplish tasks\n- Be concise but thorough in your responses\n- If you cannot complete a task, explain why\n- Always respect security boundaries"
  },
  "gateway": {
    "port": 18789,
    "host": "0.0.0.0"
  },
  "security": {
    "sandbox": true,
    "allowedTools": "${AGENT_TOOLS}"
  },
  "moldy": {
    "agentId": "${AGENT_ID}",
    "agentName": "${AGENT_NAME}",
    "redisUrl": "${REDIS_URL:-redis://localhost:6379}",
    "orchestratorUrl": "${ORCHESTRATOR_URL:-http://orchestrator:8080}"
  }
}
EOF

echo "Configuration written to $CONFIG_DIR/openclaw.json"

# Set API keys if provided
if [ -n "$ANTHROPIC_API_KEY" ]; then
    export ANTHROPIC_API_KEY
    echo "Anthropic API key configured"
fi

if [ -n "$OPENAI_API_KEY" ]; then
    export OPENAI_API_KEY
    echo "OpenAI API key configured"
fi

# Start the Moldy-OpenClaw bridge
# This connects the OpenClaw agent to the Moldy message queue
echo "Starting Moldy-OpenClaw bridge..."
exec node /agent/moldy_bridge.js
