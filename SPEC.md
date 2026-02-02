# Agent Orchestrator – Technical Specification (v2)

## 1. Goal

Build a system that can:

- Provision, launch, and manage multiple autonomous agents.
- Run each agent in its own isolated Docker environment.
- Give each agent controlled access to external resources (email, Drive, APIs).
- Provide a unified UI (Slack-like) for interaction and monitoring.
- Expose agents through external channels (Telegram, Slack, API).

> This is essentially "Kubernetes for AI agents, with identities and tools."

## 2. Core Concepts

### 2.1 Agent

An Agent is a long-running process with:

- A unique identity (name, role, description).
- A set of allowed tools.
- Its own credentials.
- Its own Docker container.
- An LLM configuration.
- Persistent state/memory.

```yaml
agent:
  id: "agent_001"
  name: "Researcher"
  role: "Web research and summarization"
  tools:
    - browser
    - email
    - google_drive
  permissions:
    email_account: researcher@domain.com
    drive_folder: /Agents/Researcher
  llm:
    provider: anthropic
    model: claude-3-sonnet
    api_key_ref: vault://llm/anthropic_key
    max_tokens_per_request: 4096
    max_requests_per_minute: 60
    temperature: 0.7
  resources:
    cpu_limit: "1.0"
    memory_limit: "512Mi"
    disk_limit: "1Gi"
```

### 2.2 LLM Configuration

Each agent connects to an LLM provider:

| Field | Description |
|-------|-------------|
| `provider` | anthropic, openai, local |
| `model` | Model identifier |
| `api_key_ref` | Vault reference (never plaintext) |
| `max_tokens_per_request` | Per-request token limit |
| `max_requests_per_minute` | Rate limit |
| `temperature` | Model temperature |

**Supported Providers:**

- Anthropic (Claude)
- OpenAI (GPT-4)
- Local (Ollama, vLLM)

## 3. System Architecture

```
User
 ↓
UI (Web / Slack / Telegram)
 ↓
Orchestrator API ←──────── Security Agent (monitors all)
 ↓                              ↓
Agent Registry ───────────┐     │
 ↓                        ↓     ↓
Provisioning Service   Monitoring Service
 ↓                        ↓
Docker Runtime  <────── Agent Containers
                              ↑
                        Security Agent
                        (monitors all traffic)
```

> The Security Agent observes all inter-component communication and agent behavior.

## 4. Main Components

### 4.1 Orchestrator API (Core Brain)

Central control plane.

**Responsibilities:**

- Create / delete agents.
- Start / stop containers.
- Route messages to agents.
- Enforce permissions.
- Track state.

**Authentication:**

- JWT tokens for user sessions.
- API keys for programmatic access.
- All endpoints require authentication except `/health`.

**Authorization (RBAC):**

| Role | Permissions |
|------|-------------|
| `admin` | Full access. Create/delete agents. Manage users. |
| `operator` | Start/stop agents. Send messages. View logs. |
| `viewer` | Read-only. View agents and logs. |

**Endpoints:**

| Method | Endpoint               | Description        | Auth |
|--------|------------------------|--------------------|------|
| POST   | `/agents`              | Create agent       | admin |
| GET    | `/agents`              | List agents        | viewer+ |
| POST   | `/agents/{id}/start`   | Start agent        | operator+ |
| POST   | `/agents/{id}/stop`    | Stop agent         | operator+ |
| POST   | `/agents/{id}/message` | Send message       | operator+ |
| GET    | `/agents/{id}/logs`    | Get logs           | viewer+ |
| GET    | `/health`              | Health check       | none |
| POST   | `/auth/token`          | Get JWT token      | none |

### 4.2 Agent Registry

Persistent metadata store.

**Stores:**

- Agent definitions.
- Tool access.
- Credentials references (never raw secrets).
- Conversation history.
- Task checkpoints.

**Schema (v1):**

```sql
-- Core tables
agents (id, name, role, config_json, state, created_at, updated_at)
agent_tools (agent_id, tool_id, permissions_json)
agent_credentials (agent_id, credential_ref, provider)

-- State persistence
conversations (id, agent_id, messages_json, created_at)
task_checkpoints (id, agent_id, task_id, state_json, created_at)

-- Audit
tool_invocations (id, agent_id, tool_id, params_json, result_json, timestamp)
```

**Implementation:**

- SQLite for v1 / dev.
- Postgres for production.

### 4.3 Message Queue

Handles async communication between components.

**Responsibilities:**

- Route messages to agents.
- Handle backpressure.
- Persist undelivered messages.
- Dead letter handling.

**Message Schema:**

```json
{
  "id": "msg_uuid",
  "agent_id": "agent_001",
  "type": "user_message | tool_result | system",
  "payload": {},
  "timestamp": "ISO8601",
  "correlation_id": "trace_uuid"
}
```

**Implementation:**

- Redis Streams for v1.
- NATS or RabbitMQ for production.

**Guarantees:**

- At-least-once delivery.
- Message persistence (survives restarts).
- 7-day retention for dead letters.

### 4.4 Provisioning Service

**Responsible for:**

- Creating external resources.
- Injecting credentials.
- Mounting volumes/secrets into containers.

**Examples:**

- Create email account.
- Generate API keys.
- Create Google Drive folder.
- Mount `/secrets/agent_001.json`.

> This is the most security-critical component.

### 4.5 Docker Agent Runtime

Each agent runs:

```
agent-base-image
  └── agent runner
        ├── LLM client
        ├── tool adapters
        └── message bus
```

**Properties:**

- No shared filesystem.
- No shared network unless allowed.
- Limited outbound permissions.

**Container Hardening:**

- Read-only root filesystem.
- No privileged mode.
- Drop all capabilities except required.
- seccomp profile: default Docker profile.
- Resource limits enforced (CPU, memory, disk).
- No access to Docker socket.

**Network Policy:**

```yaml
egress:
  - allow: api.anthropic.com:443
  - allow: api.openai.com:443
  - allow: configured_tool_endpoints
  - deny: 10.0.0.0/8      # No internal network
  - deny: 172.16.0.0/12   # No internal network
  - deny: 192.168.0.0/16  # No internal network
ingress:
  - allow: orchestrator_only
```

### 4.6 Security Agent (Infrastructure)

A privileged, always-running agent that monitors all other agents and system access.

> This is not a user-created agent. It's part of the infrastructure.

**Properties:**

- Runs in a hardened container with elevated privileges.
- Cannot be stopped or modified by operators (admin only).
- Has read access to all agent logs, tool invocations, and network traffic.
- Cannot execute tools on behalf of other agents.

**Responsibilities:**

| Function | Description |
|----------|-------------|
| Access monitoring | Track all API calls, auth attempts, permission checks |
| Behavior analysis | Detect anomalous patterns (loops, data exfil, prompt injection) |
| Policy enforcement | Real-time validation of agent actions against rules |
| Kill-switch | Terminate agents that violate security policies |
| Audit trail | Immutable log of all security-relevant events |

**Detection Rules:**

```yaml
security_rules:
  - name: loop_detection
    condition: "same_tool_call > 10 in 60s"
    action: pause_agent
    severity: critical

  - name: data_exfiltration
    condition: "outbound_bytes > 10MB in 5min"
    action: alert + rate_limit
    severity: high

  - name: prompt_injection_attempt
    condition: "message contains known_injection_patterns"
    action: log + block_message
    severity: medium

  - name: unauthorized_tool_access
    condition: "tool_call not in agent.allowed_tools"
    action: block + alert
    severity: critical

  - name: credential_access_attempt
    condition: "file_read matches /secrets/*"
    action: block + kill_agent
    severity: critical
```

**Alerts (Security-Specific):**

| Event | Action |
|-------|--------|
| Failed auth > 5 in 1min | Block IP + notify |
| Agent requests disallowed tool | Log + deny |
| Suspicious output pattern | Flag for review |
| Network connection to blocked IP | Kill agent |
| Token/key pattern in output | Redact + alert |

**Integration Points:**

```
All Agent Traffic ──→ Security Agent ──→ Monitoring Service
                           │
                           ├──→ Kill Switch
                           ├──→ Alert System
                           └──→ Audit Log (immutable)
```

**Audit Log Schema:**

```json
{
  "timestamp": "ISO8601",
  "event_type": "tool_call | auth | network | policy_violation",
  "agent_id": "agent_001",
  "user_id": "user_123",
  "action": "allowed | denied | terminated",
  "details": {},
  "risk_score": 0.0-1.0
}
```

**Non-Negotiables:**

- Security Agent logs are append-only (no deletion).
- Logs shipped to external storage (not just local).
- Security Agent restarts automatically if killed.
- Daily integrity check of audit logs.

### 4.7 Monitoring Service

**Tracks:**

- Uptime.
- Memory / CPU.
- Task queue depth.
- Error rate.
- Last action.
- Tool usage.
- LLM token consumption.
- Response latency.

**Observability Stack:**

- **Metrics**: Prometheus format, scraped every 15s.
- **Logs**: JSON structured, aggregated to central store.
- **Traces**: OpenTelemetry, correlation IDs across requests.

**Key Metrics:**

```
agent_uptime_seconds{agent_id}
agent_memory_bytes{agent_id}
agent_cpu_percent{agent_id}
agent_messages_total{agent_id, direction}
agent_tool_calls_total{agent_id, tool}
agent_llm_tokens_total{agent_id, type}
agent_errors_total{agent_id, error_type}
orchestrator_queue_depth{queue}
```

**Alerts:**

| Condition | Severity | Action |
|-----------|----------|--------|
| Agent unresponsive > 5min | Warning | Notify |
| Error rate > 10% | Warning | Notify |
| Memory > 90% | Critical | Restart |
| Agent loop detected | Critical | Kill + notify |
| Budget exceeded | Critical | Pause agent |

**Feeds:**

- Dashboard (real-time).
- Alert channels (Slack, email, PagerDuty).
- Kill-switch (manual + automatic).

## 5. Agent Lifecycle

```
CREATE → PROVISION → START → ACTIVE → (SLEEP | ERROR | STOPPED) → DESTROY
```

**States and Transitions:**

| State     | Description                                      | Trigger |
|-----------|--------------------------------------------------|---------|
| Created   | Agent defined in registry.                       | `POST /agents` |
| Provisioning | Resources being allocated.                    | Automatic after create |
| Provisioned | Ready to start. Credentials generated.        | Provisioning complete |
| Starting  | Container launching.                             | `POST /agents/{id}/start` |
| Active    | Receives messages. Executes tasks.               | Container healthy |
| Sleeping  | Container paused. State preserved.               | Idle timeout (configurable) |
| Error     | Unrecoverable failure.                           | Health check fail / crash |
| Stopped   | Container killed. State preserved.               | `POST /agents/{id}/stop` |
| Destroyed | All resources cleaned up.                        | `DELETE /agents/{id}` |

**Transition Rules:**

- `Created → Provisioning`: Automatic.
- `Provisioned → Starting`: Requires API call or auto-start flag.
- `Active → Sleeping`: After `idle_timeout` (default: 30 min).
- `Sleeping → Active`: On incoming message.
- `Error → Stopped`: Manual intervention required.
- `Stopped → Destroyed`: Explicit delete only.

**State Persistence:**

- Conversation history survives all states except Destroyed.
- Task checkpoints saved on state transitions.
- In-flight requests are cancelled on Stop/Error.

## 6. Tool System

Tools are capabilities exposed to the agent.

Each tool has:

- Adapter implementation.
- Permission scope.
- Audit trail.
- Schema for LLM function calling.

**Tool Interface:**

```python
class Tool:
    name: str
    description: str

    def get_schema(self) -> dict:
        """Returns JSON schema for LLM function calling."""
        pass

    def validate_permissions(self, agent: Agent, params: dict) -> bool:
        """Check if agent can execute with these params."""
        pass

    def execute(self, params: dict) -> ToolResult:
        """Execute the tool. Returns result or error."""
        pass

    def get_rate_limit(self) -> RateLimit:
        """Returns rate limit config for this tool."""
        pass
```

**Example tools:**

| Tool    | Description             | Rate Limit |
|---------|-------------------------|------------|
| browser | Headless web browsing   | 10/min |
| email   | Send/receive emails     | 5/min |
| drive   | Read/write files        | 20/min |
| shell   | Execute commands        | 5/min |
| http    | Call APIs               | 30/min |

**Tool Execution Flow:**

1. Agent requests tool via LLM function call.
2. Orchestrator validates permissions.
3. Rate limit checked.
4. Tool adapter executes.
5. Result logged to audit trail.
6. Result returned to agent.

**Tool calls are:**

- Logged with full params and results.
- Rate-limited per tool per agent.
- Permission-checked against agent's whitelist.
- Timeout-enforced (default: 30s).

## 7. Communication Model

### 7.1 Message Routing

All messages go through Orchestrator:

```
User → Orchestrator → Agent → Orchestrator → User
```

**Never:**

```
User → Agent directly
```

This ensures:

- Logging.
- Auditing.
- Kill switch.

### 7.2 External Channels

**Adapters:**

- Slack bot
- Telegram bot
- Web UI
- REST API

All adapters normalize into:

```json
{
  "agent_id": "agent_001",
  "sender": "user",
  "message": "Summarize today's emails"
}
```

## 8. UI / Dashboard

### 8.1 Core Views

**Agent List:**

- Status
- Role
- Uptime
- Last action

**Agent Detail:**

- Live logs
- Chat window
- Tool usage
- CPU / memory

**System View:**

- Total agents
- Active tasks
- Errors
- Costs

### 8.2 Cost Tracking

**Tracked Metrics:**

| Metric | Unit | Source |
|--------|------|--------|
| LLM tokens (input) | tokens | LLM API response |
| LLM tokens (output) | tokens | LLM API response |
| Compute time | seconds | Container runtime |
| Tool API calls | count | Tool invocations |
| External API costs | dollars | Provider webhooks |

**Budget Enforcement:**

```yaml
budget:
  daily_limit_usd: 10.00
  monthly_limit_usd: 200.00
  per_request_limit_tokens: 8000
  alerts:
    - threshold: 0.8  # 80% of limit
      action: notify
    - threshold: 1.0  # 100% of limit
      action: pause_agent
```

**Cost Attribution:**

- Per-agent breakdown.
- Per-tool breakdown.
- Per-conversation breakdown.

## 9. Security Model (Critical)

### 9.1 Isolation

- One container per agent.
- No shared volumes.
- No shared credentials.
- No lateral network access.

### 9.2 Secrets

Stored in:

- Vault / AWS Secrets Manager / 1Password.

Properties:

- Injected at runtime.
- Never visible to UI.
- Rotatable.

### 9.3 Permissions

Each agent has:

- Explicit tool whitelist.
- Explicit data scope.
- No default access.

### 9.4 Security Agent Enforcement

The Security Agent (Section 4.6) enforces security at runtime:

- **All tool calls** pass through Security Agent validation.
- **All network traffic** is monitored for anomalies.
- **All outputs** are scanned for credential leaks.
- **Policy violations** trigger immediate response (block/pause/kill).

This provides defense-in-depth: even if an agent is compromised or misbehaves, the Security Agent acts as a second line of defense.

## 10. Failure Modes (Reality Check)

### Common Failures

| Failure          | Mitigation              |
|------------------|-------------------------|
| Agent loops      | Rate limits + watchdog  |
| Credential leak  | Vault + no plaintext    |
| Container hangs  | Health checks           |
| Tool abuse       | Auditing + quotas       |
| Runaway costs    | Hard limits             |
| LLM API down     | Circuit breaker + retry |
| Message queue full | Backpressure + alerts |
| Database unavailable | Read replicas + cache |

### Recovery Procedures

| Failure | Recovery |
|---------|----------|
| Agent crash | Auto-restart with backoff (max 3 attempts) |
| Orchestrator crash | Stateless; restart resumes from DB |
| Queue failure | Messages persisted; replay on recovery |
| LLM timeout | Retry with exponential backoff |

## 11. MVP Scope (What You Should Actually Build First)

### Phase 1 (Realistic)

- Orchestrator API
- Agent registry
- Docker runtime
- **Security Agent (required from day 1)**
- Web UI (basic)
- One tool: browser
- One channel: web

> Security Agent is non-negotiable for Phase 1. Do not ship without it.

### Phase 2

- Email provisioning
- Telegram integration
- Monitoring dashboard
- Tool permissions

### Phase 3

- Google Drive
- Slack
- Multi-agent workflows
- Cost tracking

## 12. Non-Goals (For v1)

Explicitly out:

- Self-modifying agents.
- Agent-to-agent autonomy.
- Auto-scaling swarms.
- Full Kubernetes.
- Marketplace of agents.
- Custom tool marketplace.
- Multi-region deployment.
- Agent fine-tuning.

> You'll drown if you try.

## 13. Operations

### 13.1 Backup & Recovery

**What's Backed Up:**

| Data | Frequency | Retention |
|------|-----------|-----------|
| Agent registry (DB) | Daily + WAL | 30 days |
| Conversation history | Daily | 90 days |
| Audit logs | Daily | 1 year |
| Secrets | Not backed up (regenerate) | N/A |

**Recovery Targets:**

- RPO (Recovery Point Objective): 1 hour
- RTO (Recovery Time Objective): 4 hours

**Disaster Recovery:**

1. Restore database from backup.
2. Re-provision agents (credentials regenerated).
3. Agents resume from last checkpoint.

### 13.2 Deployment

**Infrastructure Requirements (v1):**

- 1 server (4 CPU, 8GB RAM minimum)
- Docker + Docker Compose
- PostgreSQL (or SQLite for dev)
- Redis

**Deployment Methods:**

- Docker Compose (dev/small)
- Single VM with systemd (production v1)
- Kubernetes (future)

**Configuration:**

```yaml
# config.yaml
orchestrator:
  port: 8080
  log_level: info

database:
  url: postgres://localhost/orchestrator

redis:
  url: redis://localhost:6379

vault:
  url: http://localhost:8200
  token_path: /run/secrets/vault_token

llm:
  default_provider: anthropic
  timeout_seconds: 120
```

**Upgrade Procedure:**

1. Stop orchestrator (agents continue running).
2. Backup database.
3. Apply migrations.
4. Deploy new version.
5. Health check.
6. Rollback if unhealthy.

## 14. The Real Risk

This project fails if:

> You build a cool UI before you build a hard security boundary.

Because this is not an AI project.

**It's a distributed systems + identity + security project disguised as AI.**

## 15. One-Line Definition

> "A secure control plane for running named, permissioned AI workers inside isolated compute boxes."

That's the product.
