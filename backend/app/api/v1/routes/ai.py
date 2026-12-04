"""Admin command and confirmed-action API routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from ai.config import ai_config
from ai.schemas.ai_schemas import (
    ActionCancelRequest,
    ActionConfirmRequest,
    ActionExecutionResponse,
    AIChatRequest,
    AIChatResponse,
)
from ai.services.action_confirmation import pending_action_store
from ai.services.action_executor import action_executor
from ai.services.admin_chat_service import get_admin_chat_service
from app.core.config import get_settings
from app.core.deps import get_current_user, get_db, require_permission
from app.core.errors import AppError
from app.core.rate_limit import RateLimitRule, get_client_ip, rate_limiter
from app.models.auth import User

router = APIRouter(prefix="/ai", tags=["admin commands"])


@router.post(
    "/admin/chat",
    response_model=AIChatResponse,
    summary="Admin commands with confirmed database changes",
)
async def admin_chat(
    request: AIChatRequest,
    http_request: Request,
    current_user: Annotated[User, Depends(require_permission("disease:read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AIChatResponse:
    """Deterministic commands for admins and experts with database modification capabilities.
    
    This endpoint allows admin/expert users to:
    - List all diseases and symptoms
    - Create new diseases (requires disease:create permission)
    - Update existing diseases (requires disease:update permission)
    - Delete diseases (requires disease:delete permission)
    - Search for diseases and symptoms
    
    Supported commands include:
    - "List all diseases"
    - "Create disease Powdery Mildew with pathogen fungal"
    - "Update disease Rust description to affects leaves"
    - "Delete disease Test Disease"
    - "Search for downy"
    
    **Permissions Required:**
    - View operations: disease:read
    - Create operations: disease:create
    - Update operations: disease:update
    - Delete operations: disease:delete (admin only)
    """
    settings = get_settings()
    client_ip = get_client_ip(http_request)
    await rate_limiter.check_limits(
        db,
        [
            RateLimitRule(
                scope="ai:admin_chat:user",
                identifier=f"user:{current_user.id}",
                max_attempts=settings.RATE_LIMIT_AI_ADMIN_USER_MAX,
                window_seconds=settings.RATE_LIMIT_AI_ADMIN_WINDOW_SEC,
            ),
            RateLimitRule(
                scope="ai:admin_chat:ip",
                identifier=client_ip,
                max_attempts=settings.RATE_LIMIT_AI_ADMIN_IP_MAX,
                window_seconds=settings.RATE_LIMIT_AI_ADMIN_WINDOW_SEC,
            ),
        ],
    )

    if not ai_config.AI_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin commands are currently disabled",
        )
    
    # Get user's highest role
    user_role = current_user.role.name if current_user.role else "grower"
    
    admin_chat_service = get_admin_chat_service()
    
    try:
        response = await admin_chat_service.handle_admin_chat(
            request=request,
            db=db,
            current_user=current_user,
            user_role=user_role,
        )
        return response
    
    except AppError:
        raise

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Admin chat failed: {e!s}",
        ) from e


@router.post(
    "/admin/actions/confirm",
    response_model=ActionExecutionResponse,
    summary="Confirm and execute a proposed administrative action",
)
async def confirm_admin_action(
    request: ActionConfirmRequest,
    http_request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ActionExecutionResponse:
    """Validate user confirmation token, verify admin permissions, and execute the proposed action.

    This endpoint is phase 2 of the two-phase confirmation workflow. It guarantees:
    - User ownership and explicit confirmation token validation
    - Permission checks on the executing administrative user
    - Expiration (TTL) and replay protection (single-use token)
    - Full audit log recording
    """
    settings = get_settings()
    client_ip = get_client_ip(http_request)
    await rate_limiter.check_limits(
        db,
        [
            RateLimitRule(
                scope="ai:admin_confirm:user",
                identifier=f"user:{current_user.id}",
                max_attempts=settings.RATE_LIMIT_AI_CONFIRM_USER_MAX,
                window_seconds=settings.RATE_LIMIT_AI_CONFIRM_WINDOW_SEC,
            ),
            RateLimitRule(
                scope="ai:admin_confirm:ip",
                identifier=client_ip,
                max_attempts=settings.RATE_LIMIT_AI_CONFIRM_IP_MAX,
                window_seconds=settings.RATE_LIMIT_AI_CONFIRM_WINDOW_SEC,
            ),
        ],
    )

    if not ai_config.AI_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin commands are currently disabled",
        )

    # 1. Validate proposal and atomically claim execution under row lock
    action = await pending_action_store.validate_and_consume(
        db=db,
        action_id=request.action_id,
        confirmation_token=request.confirmation_token,
        current_user=current_user,
    )

    # 2. Execute database mutation and audit logging in the same transaction
    try:
        message, actions_taken = await action_executor.execute_action(
            action=action,
            db=db,
            current_user=current_user,
            locale=request.locale,
        )
    except Exception as exc:
        await db.rollback()
        await pending_action_store.mark_failed(db, action.action_id, str(exc))
        raise

    return ActionExecutionResponse(
        success=True,
        message=message,
        action_id=action.action_id,
        action_type=action.action_type,
        actions_taken=actions_taken,
    )


@router.post(
    "/admin/actions/cancel",
    response_model=ActionExecutionResponse,
    summary="Cancel a proposed administrative action",
)
async def cancel_admin_action(
    request: ActionCancelRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ActionExecutionResponse:
    """Cancel a pending administrative action.

    Marks the proposal as cancelled so it cannot be confirmed or executed.
    """
    if not ai_config.AI_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin commands are currently disabled",
        )

    action = await pending_action_store.cancel_action(
        db=db,
        action_id=request.action_id,
        current_user=current_user,
        confirmation_token=request.confirmation_token,
    )

    msg = (
        f"សកម្មភាព '{action.action_type}' ត្រូវបានបោះបង់ដោយជោគជ័យ។"
        if request.locale == "km"
        else f"Action '{action.action_type}' was successfully cancelled."
    )

    return ActionExecutionResponse(
        success=True,
        message=msg,
        action_id=action.action_id,
        action_type=action.action_type,
        actions_taken=[],
    )
