"""Authentication business logic: credential verification, token issuance and rotation."""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    MAX_PASSWORD_BYTES,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_dummy_password,
    verify_password,
)
from app.models import User

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    refresh_token: str
    access_expires_at: datetime
    refresh_expires_at: datetime


def issue_tokens(user: User) -> TokenPair:
    """Issue an access/refresh pair whose payload carries user_id (sub), role and email."""
    access, access_exp = create_access_token(user.id, user.role.code, user.email)
    refresh, refresh_exp = create_refresh_token(user.id, user.role.code, user.email)
    return TokenPair(access, refresh, access_exp, refresh_exp)


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    return (
        await session.execute(select(User).where(User.email == email.strip().lower()))
    ).scalar_one_or_none()


async def authenticate(session: AsyncSession, email: str, password: str) -> User | None:
    """Return the active user for valid credentials, otherwise None.

    A dummy hash comparison runs for unknown e-mails so timing does not reveal whether
    an account exists.
    """
    user = await get_user_by_email(session, email)
    if user is None:
        verify_dummy_password(password)
        return None
    if not verify_password(password, user.password_hash) or not user.is_active:
        return None
    return user


async def refresh_tokens(session: AsyncSession, refresh_token: str) -> tuple[User, TokenPair] | None:
    """Validate a refresh token and issue a fresh pair (rotation).

    The user is reloaded so deactivated accounts and role changes take effect immediately.
    """
    try:
        claims = decode_token(refresh_token, "refresh")
        user_id = uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        logger.warning("Rejected invalid refresh token")
        return None
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        return None
    return user, issue_tokens(user)


async def change_password(
    session: AsyncSession, user: User, current_password: str, new_password: str
) -> bool:
    """Replace the password hash after verifying the current password. Caller commits."""
    if len(new_password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        return False
    if not verify_password(current_password, user.password_hash):
        return False
    user.password_hash = hash_password(new_password)
    return True
