"""System-admin user management (RF-12): list users, change role, activate / deactivate."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import Limit, Offset, commit, not_found, paginate
from app.core.auth import ADMIN_ONLY, Principal, RoleCode, require_roles
from app.db.session import get_session
from app.models import Role, User
from app.models.enums import AuditAction
from app.schemas.common import Page
from app.schemas.users import UserAdminRead, UserAdminUpdate
from app.services import audit_service

router = APIRouter(prefix="/admin/users", tags=["admin"])


def _read(user: User) -> UserAdminRead:
    return UserAdminRead(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=RoleCode(user.role.code),
        is_active=user.is_active,
        created_at=user.created_at,
    )


@router.get("", response_model=Page[UserAdminRead])
async def list_users(
    limit: Limit = 100,
    offset: Offset = 0,
    _: Principal = Depends(require_roles(*ADMIN_ONLY)),
    session: AsyncSession = Depends(get_session),
) -> Page[UserAdminRead]:
    rows, total = await paginate(session, select(User).order_by(User.email), limit, offset)
    return Page(items=[_read(u) for u in rows], total=total, limit=limit, offset=offset)


@router.patch("/{user_id}", response_model=UserAdminRead)
async def update_user(
    user_id: uuid.UUID,
    payload: UserAdminUpdate,
    request: Request,
    principal: Principal = Depends(require_roles(*ADMIN_ONLY)),
    session: AsyncSession = Depends(get_session),
) -> UserAdminRead:
    user = await session.get(User, user_id)
    if user is None:
        raise not_found()
    # An administrator cannot lock themselves out or demote their own account.
    if user.id == principal.user_id and (payload.is_active is False or (payload.role and payload.role is not RoleCode.SYSTEM_ADMIN)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You cannot deactivate or demote your own account")

    before = {"role": user.role.code, "is_active": user.is_active}
    if payload.role is not None:
        role = await session.scalar(select(Role).where(Role.code == payload.role.value))
        if role is None:
            raise not_found()
        user.role_id = role.id
        user.role = role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    after = {"role": user.role.code, "is_active": user.is_active}

    await audit_service.record(
        session,
        action=AuditAction.UPDATE,
        entity_name="User",
        entity_id=user.id,
        actor_id=principal.user_id,
        actor_role=principal.role.value,
        request=request,
        before=before,
        after=after,
        only_changes=True,
    )
    await commit(session)
    await session.refresh(user)
    return _read(user)
