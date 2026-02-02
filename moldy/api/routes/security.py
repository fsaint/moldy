"""Security monitoring routes."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from moldy.api.routes.auth import get_current_user
from moldy.core.security import TokenData
from moldy.services.security_service import SecurityService

router = APIRouter()


class SecurityRuleCreate(BaseModel):
    """Security rule creation request."""

    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    rule_type: str = Field(..., pattern="^(loop|unauthorized|pattern)$")
    config: dict[str, Any] = Field(default_factory=dict)
    action: str = Field(..., pattern="^(block|alert|pause|kill)$")
    enabled: bool = True
    priority: int = 100


class SecurityRuleUpdate(BaseModel):
    """Security rule update request."""

    description: str | None = None
    config: dict[str, Any] | None = None
    action: str | None = None
    enabled: bool | None = None
    priority: int | None = None


def get_security_service() -> SecurityService:
    """Get security service instance."""
    return SecurityService()


@router.get("/status")
async def get_security_status(
    current_user: Annotated[TokenData, Depends(get_current_user)],
    service: Annotated[SecurityService, Depends(get_security_service)],
) -> dict[str, Any]:
    """Get security agent status."""
    return await service.get_status()


@router.get("/logs")
async def get_security_logs(
    current_user: Annotated[TokenData, Depends(get_current_user)],
    service: Annotated[SecurityService, Depends(get_security_service)],
    limit: int = 50,
    level: str | None = None,
    agent_id: str | None = None,
) -> list[dict[str, Any]]:
    """Get security audit logs."""
    return await service.get_logs(limit=limit, level=level, agent_id=agent_id)


@router.get("/rules")
async def list_security_rules(
    current_user: Annotated[TokenData, Depends(get_current_user)],
    service: Annotated[SecurityService, Depends(get_security_service)],
) -> list[dict[str, Any]]:
    """List all security rules."""
    return await service.list_rules()


@router.post("/rules", status_code=status.HTTP_201_CREATED)
async def create_security_rule(
    rule_data: SecurityRuleCreate,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    service: Annotated[SecurityService, Depends(get_security_service)],
) -> dict[str, Any]:
    """Create a new security rule."""
    return await service.create_rule(
        name=rule_data.name,
        description=rule_data.description,
        rule_type=rule_data.rule_type,
        config=rule_data.config,
        action=rule_data.action,
        enabled=rule_data.enabled,
        priority=rule_data.priority,
    )


@router.get("/rules/{rule_id}")
async def get_security_rule(
    rule_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    service: Annotated[SecurityService, Depends(get_security_service)],
) -> dict[str, Any]:
    """Get a security rule by ID."""
    rule = await service.get_rule(rule_id)
    if not rule:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Security rule '{rule_id}' not found",
        )
    return rule


@router.patch("/rules/{rule_id}")
async def update_security_rule(
    rule_id: str,
    rule_data: SecurityRuleUpdate,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    service: Annotated[SecurityService, Depends(get_security_service)],
) -> dict[str, Any]:
    """Update a security rule."""
    rule = await service.update_rule(
        rule_id,
        description=rule_data.description,
        config=rule_data.config,
        action=rule_data.action,
        enabled=rule_data.enabled,
        priority=rule_data.priority,
    )
    if not rule:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Security rule '{rule_id}' not found",
        )
    return rule


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_security_rule(
    rule_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
    service: Annotated[SecurityService, Depends(get_security_service)],
) -> None:
    """Delete a security rule."""
    deleted = await service.delete_rule(rule_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Security rule '{rule_id}' not found",
        )
