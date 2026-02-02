"""Web UI routes."""

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from moldy.api.routes.auth import get_current_user, oauth2_scheme
from moldy.core.security import TokenData, validate_token
from moldy.services.agent_registry import AgentRegistry

router = APIRouter()

# Setup templates
templates_dir = Path(__file__).parent.parent.parent / "ui" / "templates"
templates = Jinja2Templates(directory=str(templates_dir))


def get_registry() -> AgentRegistry:
    """Get agent registry instance."""
    return AgentRegistry()


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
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


# WebSocket connections store
active_connections: dict[str, list[WebSocket]] = {}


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
