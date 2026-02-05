#!/bin/bash
# Moldy Agent Entrypoint
# Runs the Moldy bridge skill which uses OpenClaw CLI

set -e

echo "=== Moldy Agent (OpenClaw) ==="
echo "Agent ID: ${AGENT_ID}"
echo "Agent Name: ${AGENT_NAME}"
echo "Redis URL: ${REDIS_URL}"

# Verify OpenClaw is installed
if ! command -v openclaw &> /dev/null; then
    echo "ERROR: openclaw command not found"
    exit 1
fi

OPENCLAW_VERSION=$(openclaw --version 2>/dev/null || echo "unknown")
echo "OpenClaw version: ${OPENCLAW_VERSION}"

# Export API keys for OpenClaw
if [ -n "$ANTHROPIC_API_KEY" ]; then
    export ANTHROPIC_API_KEY
    echo "Anthropic API key configured"
fi

if [ -n "$OPENAI_API_KEY" ]; then
    export OPENAI_API_KEY
    echo "OpenAI API key configured"
fi

# =============================================================================
# Secure Credential Loading
# Credentials are mounted as read-only files at /run/secrets/ instead of
# being passed as environment variables. This is more secure because:
# - Not visible via `docker inspect`
# - Not accessible to all processes in container
# - Won't leak in logs or error messages
# =============================================================================

load_credential_file() {
    local file_path="$1"
    local env_var_name="$2"
    local json_key="$3"

    if [ -f "$file_path" ]; then
        # Read the JSON file and extract the specified key
        local value
        if [ -n "$json_key" ]; then
            value=$(cat "$file_path" | python3 -c "import sys, json; d=json.load(sys.stdin); print(d.get('$json_key', d.get('access_token', d.get('api_key', ''))))" 2>/dev/null || cat "$file_path")
        else
            # If no key specified, try common credential key names
            value=$(cat "$file_path" | python3 -c "import sys, json; d=json.load(sys.stdin); print(d.get('access_token', d.get('api_key', d.get('token', ''))))" 2>/dev/null || cat "$file_path")
        fi

        if [ -n "$value" ]; then
            export "$env_var_name"="$value"
            echo "Loaded credential: $env_var_name (from file)"
        fi
    fi
}

# Load Google credentials (used by Gmail, Drive, Calendar)
if [ -n "$GOOGLE_TOKEN_FILE" ] && [ -f "$GOOGLE_TOKEN_FILE" ]; then
    load_credential_file "$GOOGLE_TOKEN_FILE" "GOOGLE_ACCESS_TOKEN" "access_token"
    load_credential_file "$GOOGLE_TOKEN_FILE" "GOOGLE_REFRESH_TOKEN" "refresh_token"

    # For gog CLI compatibility - write credentials to gog config location
    if command -v gog &> /dev/null; then
        mkdir -p ~/.config/gog
        cp "$GOOGLE_TOKEN_FILE" ~/.config/gog/credentials.json 2>/dev/null || true
        echo "Configured gog CLI with Google credentials"
    fi
fi

# Load Slack credentials
if [ -n "$SLACK_TOKEN_FILE" ] && [ -f "$SLACK_TOKEN_FILE" ]; then
    load_credential_file "$SLACK_TOKEN_FILE" "SLACK_TOKEN" "access_token"
    load_credential_file "$SLACK_TOKEN_FILE" "SLACK_BOT_TOKEN" "bot_token"
fi

# Load Discord credentials
if [ -n "$DISCORD_TOKEN_FILE" ] && [ -f "$DISCORD_TOKEN_FILE" ]; then
    load_credential_file "$DISCORD_TOKEN_FILE" "DISCORD_BOT_TOKEN" "api_key"
fi

# Load Telegram credentials
if [ -n "$TELEGRAM_TOKEN_FILE" ] && [ -f "$TELEGRAM_TOKEN_FILE" ]; then
    load_credential_file "$TELEGRAM_TOKEN_FILE" "TELEGRAM_BOT_TOKEN" "api_key"
fi

# Load GitHub credentials
if [ -n "$GITHUB_TOKEN_FILE" ] && [ -f "$GITHUB_TOKEN_FILE" ]; then
    load_credential_file "$GITHUB_TOKEN_FILE" "GITHUB_TOKEN" "access_token"
fi

# Load Notion credentials
if [ -n "$NOTION_TOKEN_FILE" ] && [ -f "$NOTION_TOKEN_FILE" ]; then
    load_credential_file "$NOTION_TOKEN_FILE" "NOTION_TOKEN" "access_token"
fi

# Load Linear credentials
if [ -n "$LINEAR_TOKEN_FILE" ] && [ -f "$LINEAR_TOKEN_FILE" ]; then
    load_credential_file "$LINEAR_TOKEN_FILE" "LINEAR_API_KEY" "api_key"
fi

# Report which services are available
if [ -n "$AGENT_SERVICES" ]; then
    echo "Services available: ${AGENT_SERVICES}"
fi

# =============================================================================
# Configure OpenClaw plugins
# =============================================================================

# Create OpenClaw config directory
mkdir -p "${OPENCLAW_HOME:-/home/node/.openclaw}"

# Generate a gateway token from agent ID
GATEWAY_TOKEN="${AGENT_ID:-moldy-local-token}"

# Create config with gateway mode and Moldy agent tools plugin enabled
cat > "${OPENCLAW_HOME:-/home/node/.openclaw}/openclaw.json" << EOF
{
  "gateway": {
    "mode": "local",
    "port": ${GATEWAY_PORT:-18789},
    "auth": {
      "token": "${GATEWAY_TOKEN}"
    }
  },
  "plugins": {
    "entries": {
      "moldy-agent-tools": {
        "enabled": true,
        "config": {
          "apiUrl": "${MOLDY_API_URL:-http://orchestrator:8080}"
        }
      }
    }
  }
}
EOF

echo "OpenClaw plugins configured"

# Start the Moldy bridge skill directly
echo "Starting Moldy bridge skill..."
cd /agent/moldy-skill
exec node dist/index.js
