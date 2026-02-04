# Moldy 🦠

> **Warning**
> This project is under active development and is not ready for production use. APIs, features, and documentation may change without notice.

**Agent Orchestrator** - Provision, launch, and manage autonomous AI agents in isolated Docker containers with mandatory security monitoring.

Moldy uses [OpenClaw](https://github.com/openclaw/openclaw) as the agent runtime, providing a powerful, extensible AI assistant framework inside each container.

## Features

- **CLI-First Management**: Full control via the `moldy` command line tool
- **OpenClaw Agents**: Each agent is an OpenClaw instance with full tool support
- **Isolated Containers**: Each agent runs in a hardened Docker container
- **Mandatory Security**: Security Agent monitors all agent activities
- **Multi-LLM Support**: Works with Anthropic Claude and OpenAI models
- **Multi-Channel**: Agents can connect to WhatsApp, Telegram, Slack, Discord, and more
- **Web UI**: Dashboard for monitoring and interacting with agents
- **Tool System**: Browser automation, voice, canvas, and extensible skills

## Quick Start

### Prerequisites

- Python 3.11+
- Docker and Docker Compose
- Redis (included in docker-compose)

### Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/moldy.git
cd moldy

# Create and activate virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -e ".[dev]"

# Initialize configuration
moldy init

# Edit .env to add your API keys
vim .env

# Run diagnostics
moldy doctor

# Start the system
moldy start
```

### Basic Usage

```bash
# Create an agent
moldy agent create researcher --role "Web research specialist" --tools browser

# Start the agent
moldy agent start researcher

# Send a message
moldy message researcher "Search for recent AI news"

# Interactive chat
moldy chat researcher

# View status
moldy status

# Stop everything
moldy stop
```

## CLI Reference

### System Management

```bash
moldy start                    # Start entire system
moldy stop                     # Stop entire system
moldy status                   # Show all component status
moldy doctor                   # Run diagnostics
moldy logs [component]         # View logs
```

### Agent Management

```bash
moldy agent create <name> --role <role> --tools <tools>
moldy agent list
moldy agent show <id>
moldy agent delete <id>
moldy agent start <id>
moldy agent stop <id>
moldy agent restart <id>
```

### Communication

```bash
moldy message <id> "text"
moldy chat <id>                # Interactive mode
```

### Security

```bash
moldy security status
moldy security logs
moldy security rules
moldy kill <id>                # Emergency kill
```

### Service Provisioning

```bash
moldy service list                           # List available services
moldy service show <agent>                   # Show agent's services
moldy service add <agent> telegram --api-key "..."
moldy service add <agent> gmail --credentials tokens.json
moldy service remove <agent> gmail
moldy service oauth gmail --agent <agent>    # Start OAuth flow
```

### Configuration

```bash
moldy init
moldy config show
moldy config validate
```

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      CLI (moldy)                             │
└─────────────────────────┬───────────────────────────────────┘
                          │
┌─────────────────────────▼───────────────────────────────────┐
│                    FastAPI Server                            │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐    │
│  │  /agents │  │  /auth   │  │/security │  │   /ui    │    │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘    │
└─────────────────────────┬───────────────────────────────────┘
                          │
┌─────────────────────────▼───────────────────────────────────┐
│                    Services Layer                            │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │Agent Registry│  │Message Queue │  │Security Svc  │      │
│  └──────────────┘  └──────────────┘  └──────────────┘      │
└──────────┬────────────────┬────────────────┬────────────────┘
           │                │                │
┌──────────▼──────┐  ┌──────▼──────┐  ┌──────▼──────────────┐
│  Docker Agents  │  │    Redis    │  │  Security Agent    │
│  ┌───────────┐  │  │   Streams   │  │  (MANDATORY)       │
│  │ OpenClaw  │  │  └─────────────┘  └────────────────────┘
│  │  Gateway  │  │
│  │  + Bridge │  │
│  └───────────┘  │
└─────────────────┘
```

### Agent Runtime (OpenClaw)

Each agent container runs:
1. **OpenClaw Gateway** - WebSocket control plane for the agent
2. **Moldy Bridge** - Connects OpenClaw to Moldy's Redis message queue
3. **Agent Runtime** - Processes requests via OpenClaw CLI

This architecture allows agents to leverage OpenClaw's full feature set:
- Browser automation (Playwright)
- Voice/talk mode
- Canvas visual workspace
- Multi-channel messaging (WhatsApp, Telegram, Slack, etc.)
- Extensible skills platform

## Security

### Container Hardening

All agent containers run with strict security:

- Read-only root filesystem
- No privileged mode
- All capabilities dropped
- No Docker socket access
- Resource limits (CPU/memory)
- Network isolation

### Security Agent

The Security Agent runs alongside the orchestrator and:

- **Monitors all tool calls** - Every action is logged
- **Enforces rules** - Configurable detection rules
- **Auto-restarts** - Self-healing if terminated
- **Kill switch** - Emergency agent termination

### Default Security Rules

| Rule | Trigger | Action |
|------|---------|--------|
| Loop Detection | Same tool called >10x in 60s | Pause agent |
| Unauthorized Tool | Tool not in allowed list | Block + alert |
| Credential Access | Access to /secrets/*, .env | Kill agent |

## Configuration

Environment variables (set in `.env`):

```bash
# Required
MOLDY_SECRET_KEY=your-secret-key

# LLM APIs (at least one required for agents)
MOLDY_ANTHROPIC_API_KEY=your-key
MOLDY_OPENAI_API_KEY=your-key

# Model settings (OpenClaw format: provider/model)
MOLDY_DEFAULT_MODEL=anthropic/claude-sonnet-4-20250514

# Optional
MOLDY_ENV=development
MOLDY_LOG_LEVEL=INFO
MOLDY_CONTAINER_MEMORY_LIMIT=512m
MOLDY_CONTAINER_CPU_LIMIT=0.5
```

### Supported Models

Agents use OpenClaw's model format (`provider/model`):
- `anthropic/claude-opus-4-5` - Claude Opus 4.5
- `anthropic/claude-sonnet-4-20250514` - Claude Sonnet 4
- `openai/gpt-4o` - GPT-4o
- `openai/gpt-4-turbo` - GPT-4 Turbo

## Service Provisioning

Moldy allows you to provision external services for agents, giving them access to Gmail, Google Drive, Slack, and more.

### Available Services

| Service | Type | Description |
|---------|------|-------------|
| `gmail` | OAuth2 | Read and send emails |
| `google_drive` | OAuth2 | Access Google Drive files |
| `google_calendar` | OAuth2 | Manage calendar events |
| `slack` | OAuth2 | Send/receive Slack messages |
| `discord` | API Key | Discord bot integration |
| `telegram` | API Key | Telegram messaging |
| `whatsapp` | Channel | WhatsApp (requires pairing) |
| `github` | OAuth2 | Access repositories |
| `notion` | OAuth2 | Read/write Notion pages |
| `linear` | API Key | Manage Linear issues |

### Provisioning a Service

**API Key services** (Telegram, Discord, Linear):

```bash
# Get your bot token from the service provider
moldy service add my-agent telegram --api-key "123456:ABC-DEF..."
```

**OAuth2 services** (Gmail, Google Drive, Slack):

```bash
# Option 1: Provide tokens directly (from Google Cloud Console)
moldy service add my-agent gmail --credentials gmail_tokens.json

# Option 2: Use OAuth flow (requires client ID/secret in config)
moldy service oauth gmail --agent my-agent
# Opens browser for authorization
```

**Token file format** (`gmail_tokens.json`):
```json
{
  "access_token": "ya29.xxx...",
  "refresh_token": "1//xxx...",
  "expires_at": "2024-12-31T23:59:59Z"
}
```

### How It Works

1. You provision a service for an agent
2. Credentials are encrypted and stored in the database
3. When the agent starts, credentials are injected as environment variables
4. The OpenClaw agent runtime can access the service

### Security

- Credentials are encrypted at rest using Fernet symmetric encryption
- Each agent only sees credentials provisioned for it
- Revoking a service immediately clears stored credentials
- All service access is logged in the audit trail

## Development

### Running Tests

```bash
# All tests
pytest

# Unit tests only
pytest tests/unit/

# Integration tests
pytest tests/integration/

# With coverage
pytest --cov=moldy
```

### Project Structure

```
moldy/
├── cli/                    # CLI commands (Typer)
├── api/                    # FastAPI application
├── core/                   # Config, security, exceptions
├── db/                     # SQLAlchemy models
├── services/               # Business logic
├── security_agent/         # Security monitoring
├── tools/                  # Tool implementations
├── agent_runtime/          # Code inside containers
└── ui/                     # Web UI templates
```

## API Documentation

When running in development mode, API docs are available at:

- Swagger UI: http://localhost:8080/docs
- ReDoc: http://localhost:8080/redoc

## Troubleshooting

### Common Issues

**Docker connection failed**
```bash
# Ensure Docker is running
docker info

# Check Docker socket permissions
sudo chmod 666 /var/run/docker.sock
```

**Redis connection failed**
```bash
# Start Redis manually
docker run -d -p 6379:6379 redis:7-alpine
```

**Agent won't start**
```bash
# Build the agent image first
docker build -t moldy-agent:latest -f Dockerfile.agent .
```

### Logs

```bash
# View orchestrator logs
moldy logs orchestrator

# View security agent logs
moldy logs security

# View specific agent logs
moldy logs <agent-name>
```

## License

MIT License - see LICENSE file for details.

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Run tests: `pytest`
5. Submit a pull request

## Acknowledgments

Built with:
- [FastAPI](https://fastapi.tiangolo.com/)
- [Typer](https://typer.tiangolo.com/)
- [SQLAlchemy](https://www.sqlalchemy.org/)
- [Redis Streams](https://redis.io/docs/data-types/streams/)
- [Docker SDK for Python](https://docker-py.readthedocs.io/)
- [Playwright](https://playwright.dev/)
