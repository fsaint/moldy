# Getting Started with Moldy

This guide will walk you through setting up Moldy and creating your first AI agent.

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Installation](#installation)
3. [Configuration](#configuration)
4. [Starting Moldy](#starting-moldy)
5. [Creating Your First Agent](#creating-your-first-agent)
6. [Chatting with Your Agent](#chatting-with-your-agent)
7. [Updating Agents](#updating-agents)
8. [Adding Services (Gmail, Slack, etc.)](#adding-services)
9. [Monitoring & Security](#monitoring--security)
10. [Troubleshooting](#troubleshooting)

---

## Prerequisites

Before installing Moldy, ensure you have:

- **Python 3.11+** - [Download Python](https://www.python.org/downloads/)
- **Docker** - [Install Docker](https://docs.docker.com/get-docker/)
- **Docker Compose** - Usually included with Docker Desktop
- **Node.js 22+** - Required for OpenClaw agents (installed in containers)

### Verify Prerequisites

```bash
# Check Python version
python --version  # Should be 3.11 or higher

# Check Docker
docker --version
docker compose version

# Verify Docker is running
docker info
```

---

## Installation

### Option 1: Install from Source (Recommended)

```bash
# Clone the repository
git clone https://github.com/yourusername/moldy.git
cd moldy

# Create a virtual environment (recommended)
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install Moldy with development dependencies
pip install -e ".[dev]"

# Verify installation
moldy --version
```

### Option 2: Install from PyPI

```bash
pip install moldy
```

---

## Configuration

### Step 1: Initialize Moldy

```bash
moldy init
```

This creates:
- `.env` - Configuration file
- `data/` - Database directory
- `audit_logs/` - Security audit logs

### Step 2: Configure API Keys

Edit the `.env` file to add your LLM API keys:

```bash
# Open .env in your editor
nano .env  # or vim, code, etc.
```

**Required**: Add at least one LLM API key:

```env
# Anthropic Claude (recommended)
MOLDY_ANTHROPIC_API_KEY=sk-ant-api03-xxxxx

# Or OpenAI
MOLDY_OPENAI_API_KEY=sk-xxxxx
```

**Important**: Change the secret key for production:

```env
MOLDY_SECRET_KEY=your-secure-random-string-here
```

### Step 3: Verify Configuration

```bash
moldy doctor
```

You should see all checks passing:

```
✓ Python 3.11+
✓ Docker
✓ Docker daemon
✓ Docker Compose
✓ Configuration (.env)
✓ Data directory
```

---

## Starting Moldy

### Start in Foreground (Development)

```bash
moldy start
```

Press `Ctrl+C` to stop.

### Start in Background (Production)

```bash
moldy start --detach
```

### Check Status

```bash
moldy status
```

Output:
```
Moldy System Status

Component         Status      Details
─────────────────────────────────────
API Server        Healthy     0.1.0
Security Agent    Active      Violations: 0
Redis             Connected
Docker            Connected

No running agents
```

### Stop Moldy

```bash
moldy stop
```

---

## Creating Your First Agent

### Step 1: Create an Agent

```bash
moldy agent create my-assistant \
  --role "A helpful assistant that can browse the web" \
  --tools browser
```

Output:
```
Agent created successfully!
  ID: a1b2c3d4-...
  Name: my-assistant
  Status: created
```

You can also provision services inline when creating an agent using the `--service` flag. The format is `service_id:key=value[,key=value]`:

```bash
moldy agent create support-bot \
  --role "Customer support agent" \
  --tools browser \
  --service zendesk:api_key=sk-xxx \
  --service slack:token=xoxb-xxx
```

Output:
```
Agent created successfully!
  ID: e5f6g7h8-...
  Name: support-bot
  Status: created
  Service: zendesk - connected
  Service: Slack - connected
```

### Step 2: Start the Agent

```bash
moldy agent start my-assistant
```

This:
1. Builds the agent container (first time only)
2. Starts an OpenClaw instance
3. Connects it to the message queue

### Step 3: Verify Agent is Running

```bash
moldy agent list
```

Output:
```
┌──────────┬──────────────┬─────────────────────────────┬────────┬───────────┬─────────┐
│ ID       │ Name         │ Role                        │ Status │ Container │ Tools   │
├──────────┼──────────────┼─────────────────────────────┼────────┼───────────┼─────────┤
│ a1b2c3d4 │ my-assistant │ A helpful assistant that... │ active │ 8f3a2b... │ browser │
└──────────┴──────────────┴─────────────────────────────┴────────┴───────────┴─────────┘
```

---

## Chatting with Your Agent

### Send a Single Message

```bash
moldy message my-assistant "What is the weather like in New York?"
```

### Interactive Chat Mode

```bash
moldy chat my-assistant
```

```
Interactive chat with my-assistant
Type 'exit' or 'quit' to end the session
Type '/clear' to clear the screen

You> Search for the top tech news today
Agent> I'll browse the web to find today's top tech news...

[Uses browser tool to search]

Here are today's top tech stories:
1. ...
2. ...
3. ...

You> exit
Ending chat session.
```

### Web UI

Open your browser to: **http://localhost:8080/ui**

The dashboard shows:
- All your agents
- Status and health
- Chat interface
- Logs and metrics

---

## Updating Agents

Use `moldy agent update` to change an agent's configuration after creation.

### Update Role or Tools

```bash
moldy agent update my-assistant \
  --role "A helpful assistant that browses the web and manages files" \
  --tools browser,file_read
```

### Add Services to an Existing Agent

Use `--service` to provision new services (or update credentials for existing ones):

```bash
moldy agent update my-assistant \
  --service telegram:bot_token=123456789:ABCdefGHI
```

You can combine configuration changes and service provisioning in a single command:

```bash
moldy agent update my-assistant \
  --role "Updated role" \
  --tools browser,agent_management \
  --service zendesk:api_key=sk-new \
  --service slack:token=xoxb-xxx
```

Services are additive — existing services that aren't specified are left unchanged.

---

## Adding Services

Give your agent access to external services like Gmail, Slack, or GitHub.

You can provision services in two ways:
- **Inline** with `--service` during `moldy agent create` or `moldy agent update` (see above)
- **Standalone** with `moldy service add` (shown below)

Both approaches support any service ID — built-in services (Gmail, Slack, GitHub, etc.) and custom ones (Zendesk, Jira, etc.) alike. Unknown service IDs default to API key type.

### List Available Services

```bash
moldy service list
```

```
┌─────────────────┬────┬──────────────────┬──────────┬─────────────────────────────┐
│ ID              │    │ Name             │ Type     │ Description                 │
├─────────────────┼────┼──────────────────┼──────────┼─────────────────────────────┤
│ gmail           │ 📧 │ Gmail            │ oauth2   │ Read and send emails        │
│ google_drive    │ 📁 │ Google Drive     │ oauth2   │ Access files in Google...   │
│ slack           │ 💬 │ Slack            │ oauth2   │ Send and receive Slack...   │
│ telegram        │ ✈️ │ Telegram         │ api_key  │ Send and receive Telegram...|
│ discord         │ 🎮 │ Discord          │ api_key  │ Connect to Discord servers  │
│ github          │ 🐙 │ GitHub           │ oauth2   │ Access GitHub repositories  │
└─────────────────┴────┴──────────────────┴──────────┴─────────────────────────────┘
```

### Example: Add Telegram Bot

```bash
# 1. Get a bot token from @BotFather on Telegram

# 2. Provision it for your agent
moldy service add my-assistant telegram --api-key "123456789:ABCdefGHI..."

# 3. Verify
moldy service show my-assistant
```

### Example: Add Gmail Access

For OAuth2 services like Gmail, you need to:

1. **Create OAuth credentials** in [Google Cloud Console](https://console.cloud.google.com/)
2. **Get tokens** through the OAuth flow
3. **Save tokens** to a JSON file:

```json
{
  "access_token": "ya29.a0AfH6SMBx...",
  "refresh_token": "1//0eXXXX...",
  "token_uri": "https://oauth2.googleapis.com/token",
  "client_id": "your-client-id.apps.googleusercontent.com",
  "client_secret": "your-client-secret",
  "expiry": "2024-12-31T23:59:59Z"
}
```

4. **Provision the service**:

```bash
moldy service add my-assistant gmail --credentials gmail_tokens.json
```

5. **Restart the agent** to pick up new credentials:

```bash
moldy agent restart my-assistant
```

Now your agent can read and send emails!

---

## Monitoring & Security

### View Security Status

```bash
moldy security status
```

```
Security Agent Status

  Status:          Active
  Uptime:          2h 34m
  Violations:      0
  Blocked Actions: 3
  Active Rules:    4
```

### View Audit Logs

```bash
moldy security logs
```

```
┌─────────────────────┬─────────┬──────────┬─────────────────────────┬─────────────┐
│ Timestamp           │ Level   │ Agent    │ Event                   │ Details     │
├─────────────────────┼─────────┼──────────┼─────────────────────────┼─────────────┤
│ 2024-01-15 10:23:45 │ info    │ a1b2c3d4 │ agent_started          │             │
│ 2024-01-15 10:24:12 │ info    │ a1b2c3d4 │ tool_call              │ browser     │
│ 2024-01-15 10:25:33 │ blocked │ a1b2c3d4 │ unauthorized_tool      │ file_write  │
└─────────────────────┴─────────┴──────────┴─────────────────────────┴─────────────┘
```

### View Security Rules

```bash
moldy security rules
```

### Emergency Kill

If an agent is misbehaving:

```bash
moldy kill my-assistant --force
```

This immediately terminates the agent container.

---

## Troubleshooting

### "Docker not found"

Ensure Docker is installed and running:

```bash
docker info
```

If not running, start Docker Desktop or the Docker daemon.

### "Redis connection failed"

Redis starts automatically with `moldy start`. If running manually:

```bash
docker run -d -p 6379:6379 redis:7-alpine
```

### "Agent won't start"

1. Check if the agent image exists:
   ```bash
   docker images | grep moldy-agent
   ```

2. Build it manually if needed:
   ```bash
   docker build -t moldy-agent:latest -f Dockerfile.agent .
   ```

3. Check agent logs:
   ```bash
   moldy logs my-assistant
   ```

### "API authentication failed"

1. Check your token:
   ```bash
   moldy auth status
   ```

2. Re-login:
   ```bash
   moldy auth login
   # Default: admin / admin
   ```

### "LLM API errors"

1. Verify your API key is set:
   ```bash
   moldy config show | grep API
   ```

2. Check the key is valid by testing directly:
   ```bash
   curl https://api.anthropic.com/v1/messages \
     -H "x-api-key: $MOLDY_ANTHROPIC_API_KEY" \
     -H "content-type: application/json" \
     -d '{"model":"claude-sonnet-4-20250514","max_tokens":10,"messages":[{"role":"user","content":"Hi"}]}'
   ```

### View All Logs

```bash
# Orchestrator logs
moldy logs orchestrator

# Security agent logs
moldy logs security

# Specific agent logs
moldy logs my-assistant

# Follow logs in real-time
moldy logs my-assistant -f
```

---

## Next Steps

Now that you have Moldy running:

1. **Explore the Web UI** at http://localhost:8080/ui
2. **Read the API docs** at http://localhost:8080/docs
3. **Create specialized agents** for different tasks
4. **Connect services** like Gmail, Slack, GitHub
5. **Set up custom security rules** for your use case

### Example: Research Agent

```bash
# Create a research agent with browser access
moldy agent create researcher \
  --role "Research assistant that finds and summarizes information from the web" \
  --tools browser

moldy agent start researcher
moldy chat researcher
```

### Example: Email Assistant

```bash
# Create an email agent with Telegram integration in one step
moldy agent create email-bot \
  --role "Email assistant that helps manage and respond to emails" \
  --tools browser \
  --service telegram:bot_token=123456789:ABCdefGHI

# Or add Gmail access separately (OAuth requires a credentials file)
moldy service add email-bot gmail --credentials gmail_tokens.json

moldy agent start email-bot
moldy message email-bot "Summarize my unread emails from today"
```

---

## Getting Help

- **Documentation**: See [README.md](README.md)
- **API Reference**: http://localhost:8080/docs (when running)
- **Issues**: https://github.com/yourusername/moldy/issues

Happy orchestrating! 🦠
