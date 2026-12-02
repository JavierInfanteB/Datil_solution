import hashlib
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import commit
from app.core.auth import RoleCode, get_current_active_user
from app.db.session import get_session
from app.models import User
from app.models.enums import AuditAction, AuditStatus
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    RefreshRequest,
    TokenResponse,
    UserRead,
)
from app.services import audit_service, auth_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


def _invalid_credentials() -> HTTPException:
    # Same response for unknown e-mail, wrong password and deactivated account.
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _user_read(user: User) -> UserRead:
    return UserRead(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=RoleCode(user.role.code),
        is_active=user.is_active,
    )


def _token_response(user: User, tokens: auth_service.TokenPair) -> TokenResponse:
    return TokenResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        access_expires_at=tokens.access_expires_at,
        refresh_expires_at=tokens.refresh_expires_at,
        user=_user_read(user),
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest, request: Request, session: AsyncSession = Depends(get_session)
) -> TokenResponse:
    user = await auth_service.authenticate(session, payload.email, payload.password)
    if user is None:
        # The e-mail is stored only as a hash so the trail never holds raw login attempts.
        email_digest = hashlib.sha256(payload.email.strip().lower().encode()).hexdigest()[:16]
        await audit_service.record(
            session,
            action=AuditAction.LOGIN,
            entity_name="User",
            request=request,
            after={"email_sha256": email_digest},
            status=AuditStatus.FAILED,
            commit=True,
        )
        logger.warning("Failed login attempt")
        raise _invalid_credentials()

    tokens = auth_service.issue_tokens(user)
    await audit_service.record(
        session,
        action=AuditAction.LOGIN,
        entity_name="User",
        entity_id=user.id,
        actor_id=user.id,
        actor_role=user.role.code,
        request=request,
    )
    await commit(session)
    return _token_response(user, tokens)


@router.get("/me", response_model=UserRead)
async def me(user: User = Depends(get_current_active_user)) -> UserRead:
    return _user_read(user)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    payload: RefreshRequest, session: AsyncSession = Depends(get_session)
) -> TokenResponse:
    result = await auth_service.refresh_tokens(session, payload.refresh_token)
    if result is None:
        raise _invalid_credentials()
    user, tokens = result
    return _token_response(user, tokens)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    user: User = Depends(get_current_active_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    changed = await auth_service.change_password(
        session, user, payload.current_password, payload.new_password
    )
    if not changed:
        await audit_service.record(
            session,
            action=AuditAction.UPDATE,
            entity_name="User",
            entity_id=user.id,
            actor_id=user.id,
            actor_role=user.role.code,
            request=request,
            after={"password_changed": False},
            status=AuditStatus.FAILED,
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Password could not be changed"
        )

    await audit_service.record(
        session,
        action=AuditAction.UPDATE,
        entity_name="User",
        entity_id=user.id,
        actor_id=user.id,
        actor_role=user.role.code,
        request=request,
        after={"password_changed": True},
    )
    await commit(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
