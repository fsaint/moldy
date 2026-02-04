"""Web UI routes."""

import asyncio
import json
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from fastapi.responses import RedirectResponse

from moldy.api.routes.auth import get_current_user, oauth2_scheme
from moldy.core.security import TokenData, validate_token
from moldy.services.agent_registry import AgentRegistry
from moldy.services.channel_service import ChannelService
from moldy.services.message_queue import MessageQueue

router = APIRouter()

# Setup templates
templates_dir = Path(__file__).parent.parent.parent / "ui" / "templates"
templates = Jinja2Templates(directory=str(templates_dir))

# Global WebSocket connections: client_id -> WebSocket
global_connections: dict[str, WebSocket] = {}

# Client subscriptions: client_id -> set of agent_ids they're subscribed to
client_subscriptions: dict[str, set[str]] = {}


def get_registry() -> AgentRegistry:
    """Get agent registry instance."""
    return AgentRegistry()


def get_channel_service() -> ChannelService:
    """Get channel service instance."""
    return ChannelService()


@router.get("")
@router.get("/")
async def ui_root() -> RedirectResponse:
    """Redirect /ui to /ui/chat."""
    return RedirectResponse(url="/ui/chat", status_code=307)


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    registry: Annotated[AgentRegistry, Depends(get_registry)],
) -> HTMLResponse:
    """Render the main dashboard."""
    try:
        agents = await registry.list_agents()
        agents_data = [agent.to_dict() for agent in agents]
    except Exception:
        agents_data = []

    return templates.TemplateResponse(
        "agents.html",
        {
            "request": request,
            "agents": agents_data,
            "title": "Moldy Dashboard",
        },
    )


@router.get("/agents/{agent_id}", response_class=HTMLResponse)
async def agent_detail(
    request: Request,
    agent_id: str,
    registry: Annotated[AgentRegistry, Depends(get_registry)],
) -> HTMLResponse:
    """Render agent detail page."""
    try:
        agent = await registry.get_agent(agent_id)
        agent_data = agent.to_dict()
    except Exception:
        raise HTTPException(status_code=404, detail="Agent not found")

    return templates.TemplateResponse(
        "agent_detail.html",
        {
            "request": request,
            "agent": agent_data,
            "title": f"Agent: {agent_data['name']}",
        },
    )


@router.get("/chat", response_class=HTMLResponse)
@router.get("/chat/", response_class=HTMLResponse)
async def chat_page(
    request: Request,
    registry: Annotated[AgentRegistry, Depends(get_registry)],
) -> HTMLResponse:
    """Render the Slack-like chat interface."""
    try:
        agents = await registry.list_agents()
        agents_data = [agent.to_dict() for agent in agents]
    except Exception:
        agents_data = []

    return templates.TemplateResponse(
        "chat.html",
        {
            "request": request,
            "agents": agents_data,
            "selected_agent_id": None,
            "title": "Chat",
        },
    )


@router.get("/chat/{agent_id}", response_class=HTMLResponse)
async def chat_with_agent(
    request: Request,
    agent_id: str,
    registry: Annotated[AgentRegistry, Depends(get_registry)],
) -> HTMLResponse:
    """Render chat interface with a specific agent selected."""
    try:
        agents = await registry.list_agents()
        agents_data = [agent.to_dict() for agent in agents]
        # Verify the selected agent exists
        await registry.get_agent(agent_id)
    except Exception:
        agents_data = []

    return templates.TemplateResponse(
        "chat.html",
        {
            "request": request,
            "agents": agents_data,
            "selected_agent_id": agent_id,
            "title": "Chat",
        },
    )


# WebSocket connections store (per-agent, legacy)
active_connections: dict[str, list[WebSocket]] = {}


# NOTE: /ws/global MUST be defined before /ws/{agent_id} to avoid "global" being matched as an agent_id
@router.websocket("/ws/global")
async def global_websocket_endpoint(
    websocket: WebSocket,
    token: str | None = None,
) -> None:
    """Global WebSocket endpoint for real-time chat updates."""
    # Validate token if provided
    if token:
        try:
            validate_token(token)
        except Exception:
            await websocket.close(code=4001, reason="Invalid token")
            return

    await websocket.accept()

    # Generate unique client ID
    client_id = str(uuid.uuid4())
    global_connections[client_id] = websocket
    client_subscriptions[client_id] = set()

    # Send initial agent list with channels
    try:
        print(f">>> WebSocket client {client_id} connected, sending initial data...", flush=True)

        registry = AgentRegistry()
        agents = await registry.list_agents()
        agents_data = [
            {
                "id": str(a.id),
                "name": a.name,
                "status": a.status,
                "role": a.role,
                "auto_start": a.auto_start,
                "channels": a.config.get("channels", ["general"]),
                "last_active_at": a.last_active_at.isoformat() if a.last_active_at else None,
            }
            for a in agents
        ]
        await websocket.send_json({
            "type": "agents_list",
            "agents": agents_data,
        })
        print(f">>> Sent agents_list with {len(agents_data)} agents", flush=True)

        # Also send channels list
        channel_service = ChannelService()
        channels = await channel_service.get_channels_with_agents()
        await websocket.send_json({
            "type": "channels_list",
            "channels": channels,
        })
        print(f">>> Sent channels_list with {len(channels)} channels", flush=True)
    except Exception as e:
        print(f">>> ERROR sending initial data to WebSocket: {e}", flush=True)
        import traceback
        traceback.print_exc()

    try:
        while True:
            # Receive message from client
            data = await websocket.receive_json()
            msg_type = data.get("type", "")

            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})

            elif msg_type == "get_channels":
                # Get channels with agents
                try:
                    channel_service = ChannelService()
                    channels = await channel_service.get_channels_with_agents()
                    await websocket.send_json({
                        "type": "channels_list",
                        "channels": channels,
                    })
                except Exception as e:
                    await websocket.send_json({
                        "type": "error",
                        "message": f"Failed to get channels: {e}",
                    })

            elif msg_type == "subscribe_channel":
                # Subscribe to all agents in a channel
                channel_name = data.get("channel_name")
                if channel_name:
                    try:
                        channel_service = ChannelService()
                        agents = await channel_service.get_agents_in_channel(channel_name)
                        for agent in agents:
                            client_subscriptions[client_id].add(str(agent.id))
                        await websocket.send_json({
                            "type": "subscribed_channel",
                            "channel_name": channel_name,
                            "agent_ids": [str(a.id) for a in agents],
                        })
                    except Exception as e:
                        await websocket.send_json({
                            "type": "error",
                            "message": f"Failed to subscribe to channel: {e}",
                        })

            elif msg_type == "subscribe":
                # Subscribe to an agent's messages
                agent_id = data.get("agent_id")
                if agent_id:
                    client_subscriptions[client_id].add(agent_id)
                    await websocket.send_json({
                        "type": "subscribed",
                        "agent_id": agent_id,
                    })

            elif msg_type == "unsubscribe":
                # Unsubscribe from an agent
                agent_id = data.get("agent_id")
                if agent_id and agent_id in client_subscriptions[client_id]:
                    client_subscriptions[client_id].discard(agent_id)
                    await websocket.send_json({
                        "type": "unsubscribed",
                        "agent_id": agent_id,
                    })

            elif msg_type == "message":
                # Send a message to an agent
                agent_id = data.get("agent_id")
                content = data.get("content", "")

                if not agent_id or not content:
                    await websocket.send_json({
                        "type": "error",
                        "message": "Missing agent_id or content",
                    })
                    continue

                try:
                    # Check agent status
                    registry = AgentRegistry()
                    agent = await registry.get_agent(agent_id)

                    if agent.status != "active":
                        await websocket.send_json({
                            "type": "error",
                            "agent_id": agent_id,
                            "message": f"Agent is not active (status: {agent.status})",
                        })
                        continue

                    # Broadcast typing indicator
                    await broadcast_typing(agent_id, True)

                    # Send message through message queue
                    mq = MessageQueue()
                    result = await mq.send_message(agent_id, content)

                    # Broadcast typing stopped
                    await broadcast_typing(agent_id, False)

                    # Broadcast the response to all subscribed clients
                    await broadcast_message(
                        agent_id,
                        "assistant",
                        result.get("response", ""),
                        result.get("metadata", {}),
                    )

                except Exception as e:
                    await broadcast_typing(agent_id, False)
                    await websocket.send_json({
                        "type": "error",
                        "agent_id": agent_id,
                        "message": str(e),
                    })

            elif msg_type == "get_messages":
                # Get message history for an agent
                agent_id = data.get("agent_id")
                limit = data.get("limit", 50)
                offset = data.get("offset", 0)

                if agent_id:
                    try:
                        registry = AgentRegistry()
                        messages = await registry.get_agent_messages(
                            agent_id, limit=limit, offset=offset
                        )
                        await websocket.send_json({
                            "type": "message_history",
                            "agent_id": agent_id,
                            "messages": [
                                {
                                    "id": str(m["id"]),
                                    "role": m["role"],
                                    "content": m["content"],
                                    "created_at": m["created_at"],
                                    "metadata": m.get("metadata") or {},
                                }
                                for m in messages
                            ],
                        })
                    except Exception as e:
                        await websocket.send_json({
                            "type": "error",
                            "message": f"Failed to get messages: {e}",
                        })

    except WebSocketDisconnect:
        pass
    finally:
        # Clean up
        if client_id in global_connections:
            del global_connections[client_id]
        if client_id in client_subscriptions:
            del client_subscriptions[client_id]


@router.websocket("/ws/{agent_id}")
async def websocket_endpoint(
    websocket: WebSocket,
    agent_id: str,
    token: str | None = None,
) -> None:
    """WebSocket endpoint for real-time agent communication."""
    # Validate token if provided
    if token:
        try:
            validate_token(token)
        except Exception:
            await websocket.close(code=4001, reason="Invalid token")
            return

    await websocket.accept()

    # Add to connections
    if agent_id not in active_connections:
        active_connections[agent_id] = []
    active_connections[agent_id].append(websocket)

    try:
        while True:
            # Receive message from client
            data = await websocket.receive_json()

            # Handle different message types
            msg_type = data.get("type", "message")

            if msg_type == "message":
                # Process message and send response
                # In production, this would go through the message queue
                response = {
                    "type": "response",
                    "agent_id": agent_id,
                    "content": f"Received: {data.get('content', '')}",
                }
                await websocket.send_json(response)

            elif msg_type == "ping":
                await websocket.send_json({"type": "pong"})

    except WebSocketDisconnect:
        # Remove from connections
        if agent_id in active_connections:
            active_connections[agent_id].remove(websocket)
            if not active_connections[agent_id]:
                del active_connections[agent_id]


async def broadcast_to_agent(agent_id: str, message: dict[str, Any]) -> None:
    """Broadcast a message to all connections for an agent."""
    if agent_id in active_connections:
        for connection in active_connections[agent_id]:
            try:
                await connection.send_json(message)
            except Exception:
                pass


async def broadcast_agent_status(agent_id: str, status: str, last_active_at: str | None = None) -> None:
    """Broadcast agent status change to all connected clients."""
    message = {
        "type": "agent_status",
        "agent_id": agent_id,
        "status": status,
        "last_active_at": last_active_at,
    }

    disconnected = []
    for client_id, ws in global_connections.items():
        try:
            await ws.send_json(message)
        except Exception:
            disconnected.append(client_id)

    # Clean up disconnected clients
    for client_id in disconnected:
        if client_id in global_connections:
            del global_connections[client_id]
        if client_id in client_subscriptions:
            del client_subscriptions[client_id]


async def broadcast_message(agent_id: str, role: str, content: str, metadata: dict | None = None) -> None:
    """Broadcast a message to all clients subscribed to an agent."""
    message = {
        "type": "message",
        "agent_id": agent_id,
        "role": role,
        "content": content,
        "metadata": metadata or {},
    }

    disconnected = []
    for client_id, ws in global_connections.items():
        # Only send to clients subscribed to this agent
        if agent_id in client_subscriptions.get(client_id, set()):
            try:
                await ws.send_json(message)
            except Exception:
                disconnected.append(client_id)

    # Clean up disconnected clients
    for client_id in disconnected:
        if client_id in global_connections:
            del global_connections[client_id]
        if client_id in client_subscriptions:
            del client_subscriptions[client_id]


async def broadcast_typing(agent_id: str, is_typing: bool) -> None:
    """Broadcast typing indicator to all clients subscribed to an agent."""
    message = {
        "type": "typing",
        "agent_id": agent_id,
        "is_typing": is_typing,
    }

    for client_id, ws in global_connections.items():
        if agent_id in client_subscriptions.get(client_id, set()):
            try:
                await ws.send_json(message)
            except Exception:
                pass
