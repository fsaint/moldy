"""Service provisioning routes."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from moldy.api.routes.auth import get_current_user
from moldy.core.security import TokenData
from moldy.services.service_registry import ServiceRegistry

router = APIRouter()


class ServiceProvisionRequest(BaseModel):
    """Request to provision a service for an agent."""
    service_id: str = Field(..., description="Service ID (e.g., 'gmail', 'slack')")
    credentials: dict[str, Any] = Field(..., description="Service credentials")


class OAuthStartRequest(BaseModel):
    """Request to start OAuth flow."""
    service_id: str
    redirect_uri: str


def get_service_registry() -> ServiceRegistry:
    """Get service registry instance."""
    return ServiceRegistry()


@router.get("/services")
async def list_available_services(
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[ServiceRegistry, Depends(get_service_registry)],
) -> list[dict[str, Any]]:
    """List all available services that can be provisioned."""
    return registry.list_available_services()


@router.get("/services/{service_id}")
async def get_service_info(
    service_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[ServiceRegistry, Depends(get_service_registry)],
) -> dict[str, Any]:
    """Get information about a specific service."""
    service = registry.get_service_definition(service_id)
    if not service:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{service_id}' not found",
        )
    return {
        "id": service_id,
        **service,
    }


@router.get("/agents/{agent_id}/services")
async def get_agent_services(
    agent_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[ServiceRegistry, Depends(get_service_registry)],
) -> list[dict[str, Any]]:
    """Get all services provisioned for an agent."""
    return await registry.get_agent_services(agent_id)


@router.post("/agents/{agent_id}/services", status_code=status.HTTP_201_CREATED)
async def provision_service(
    agent_id: str,
    request: ServiceProvisionRequest,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[ServiceRegistry, Depends(get_service_registry)],
) -> dict[str, Any]:
    """Provision a service for an agent.

    For OAuth services, use the OAuth flow endpoints instead.
    For API key services, provide the key in credentials.

    Example credentials:
    - API Key: {"api_key": "your-key"}
    - OAuth: {"access_token": "...", "refresh_token": "...", "expires_at": "..."}
    """
    try:
        return await registry.provision_service(
            agent_id=agent_id,
            service_id=request.service_id,
            credentials=request.credentials,
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.delete("/agents/{agent_id}/services/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_service(
    agent_id: str,
    service_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[ServiceRegistry, Depends(get_service_registry)],
) -> None:
    """Revoke a service from an agent."""
    revoked = await registry.revoke_service(agent_id, service_id)
    if not revoked:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{service_id}' not found for agent '{agent_id}'",
        )


@router.post("/services/oauth/start")
async def start_oauth_flow(
    request: OAuthStartRequest,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[ServiceRegistry, Depends(get_service_registry)],
) -> dict[str, Any]:
    """Start an OAuth flow for a service.

    Returns the authorization URL to redirect the user to.
    """
    import secrets

    state = secrets.token_urlsafe(32)
    url = registry.generate_oauth_url(
        service_id=request.service_id,
        redirect_uri=request.redirect_uri,
        state=state,
    )

    if not url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"OAuth not available for service '{request.service_id}'",
        )

    return {
        "authorization_url": url,
        "state": state,
        "service_id": request.service_id,
    }


@router.post("/services/oauth/callback")
async def oauth_callback(
    code: str,
    state: str,
    service_id: str,
    agent_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[ServiceRegistry, Depends(get_service_registry)],
) -> dict[str, Any]:
    """Handle OAuth callback and provision the service.

    This endpoint exchanges the authorization code for tokens
    and provisions the service for the agent.
    """
    # In a real implementation, you would:
    # 1. Verify the state matches what was sent
    # 2. Exchange the code for tokens
    # 3. Store the tokens encrypted

    # For now, return a placeholder
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="OAuth callback handling requires additional setup. "
               "Please provision the service manually with tokens.",
    )
