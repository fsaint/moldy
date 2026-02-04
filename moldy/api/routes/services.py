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
    state: str | None = None  # Optional - will be generated if not provided
    scopes: list[str] | None = None  # Optional - uses service defaults if not provided


class OAuthExchangeRequest(BaseModel):
    """Request to exchange OAuth code for tokens."""
    service_id: str
    code: str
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


@router.get("/services/{service_id}/scopes")
async def get_service_scopes(
    service_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[ServiceRegistry, Depends(get_service_registry)],
) -> dict[str, Any]:
    """Get available OAuth scopes for a service.

    Returns a list of scope names with descriptions.
    """
    service = registry.get_service_definition(service_id)
    if not service:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{service_id}' not found",
        )

    if service.get("type") != "oauth2":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Service '{service_id}' does not use OAuth",
        )

    return {
        "service_id": service_id,
        "default_scopes": service.get("default_scopes", []),
        "available_scopes": registry.get_available_scopes(service_id),
    }


@router.post("/services/oauth/start")
async def start_oauth_flow(
    request: OAuthStartRequest,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[ServiceRegistry, Depends(get_service_registry)],
) -> dict[str, Any]:
    """Start an OAuth flow for a service.

    Returns the authorization URL to redirect the user to.

    Scopes can be specified as short names (e.g., ["read", "send"]) or full
    OAuth scope URLs. If not specified, the service's default scopes are used.
    """
    import secrets

    state = request.state or secrets.token_urlsafe(32)
    url = registry.generate_oauth_url(
        service_id=request.service_id,
        redirect_uri=request.redirect_uri,
        state=state,
        scopes=request.scopes,
    )

    if not url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"OAuth not available for service '{request.service_id}'",
        )

    # Return which scopes will be requested
    resolved_scopes = registry.resolve_scopes(request.service_id, request.scopes)

    return {
        "authorization_url": url,
        "state": state,
        "service_id": request.service_id,
        "scopes": resolved_scopes,
    }


@router.post("/services/oauth/exchange")
async def exchange_oauth_code(
    request: OAuthExchangeRequest,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[ServiceRegistry, Depends(get_service_registry)],
) -> dict[str, Any]:
    """Exchange an OAuth authorization code for access tokens.

    This endpoint handles the token exchange step of the OAuth flow.
    The returned tokens can then be used to provision the service for an agent.
    """
    import httpx

    from moldy.core.config import settings

    # Get service and provider info
    service_def = registry.get_service_definition(request.service_id)
    if not service_def:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{request.service_id}' not found",
        )

    provider = service_def.get("provider")
    from moldy.services.service_registry import OAUTH_PROVIDERS
    provider_config = OAUTH_PROVIDERS.get(provider)

    if not provider_config:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"OAuth provider '{provider}' not configured",
        )

    # Get client credentials from settings
    client_id = getattr(settings, f"{provider}_client_id", None)
    client_secret = getattr(settings, f"{provider}_client_secret", None)

    if not client_id or not client_secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"OAuth credentials for '{provider}' not configured in settings",
        )

    # Exchange code for tokens
    token_url = provider_config["token_url"]

    async with httpx.AsyncClient() as client:
        try:
            # Build token request
            token_data = {
                "client_id": client_id,
                "client_secret": client_secret,
                "code": request.code,
                "redirect_uri": request.redirect_uri,
                "grant_type": "authorization_code",
            }

            # GitHub expects Accept header for JSON
            headers = {}
            if provider == "github":
                headers["Accept"] = "application/json"

            response = await client.post(
                token_url,
                data=token_data,
                headers=headers,
            )

            if response.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Token exchange failed: {response.text}",
                )

            tokens = response.json()

            # Normalize token response (different providers use different field names)
            result = {
                "access_token": tokens.get("access_token"),
                "token_type": tokens.get("token_type", "Bearer"),
            }

            # Optional fields
            if "refresh_token" in tokens:
                result["refresh_token"] = tokens["refresh_token"]
            if "expires_in" in tokens:
                result["expires_in"] = tokens["expires_in"]
            if "scope" in tokens:
                result["scope"] = tokens["scope"]

            return result

        except httpx.RequestError as e:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to connect to OAuth provider: {e}",
            )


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

    Note: For browser-based OAuth flows, use the CLI command
    'moldy service auth' which handles the callback locally.
    """
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Use 'moldy service auth <service> <agent>' CLI command for OAuth flow",
    )


@router.post("/agents/{agent_id}/services/{service_id}/refresh")
async def refresh_service_tokens(
    agent_id: str,
    service_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[ServiceRegistry, Depends(get_service_registry)],
) -> dict[str, Any]:
    """Refresh OAuth tokens for a specific service."""
    refreshed = await registry.refresh_service_tokens(agent_id, service_id)
    return {"refreshed": refreshed, "service_id": service_id}


@router.post("/agents/{agent_id}/services/refresh")
async def refresh_all_service_tokens(
    agent_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    registry: Annotated[ServiceRegistry, Depends(get_service_registry)],
) -> dict[str, Any]:
    """Refresh OAuth tokens for all services of an agent."""
    result = await registry.refresh_all_agent_tokens(agent_id)
    return result
