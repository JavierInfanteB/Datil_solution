"""Bearer-token authentication and role-based authorization (fail closed).

`get_principal` validates the signed access token only. `get_current_user` additionally
reloads the account from the database, and `get_current_active_user` rejects deactivated
accounts, so disabling a user or changing their role takes effect immediately instead of
when the token expires. `require_roles` builds on the latter and treats the database role
as authoritative.

Access-token claims: `sub` (user UUID), `role` (a RoleCode), `email`, `typ` == "access", `exp`.
"""

import enum
import logging
import uuid
from collections.abc import Callable, Coroutine
from typing import Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_token
from app.db.session import get_session
from app.models import User

logger = logging.getLogger(__name__)

_bearer = HTTPBearer(auto_error=False)


class RoleCode(enum.StrEnum):
    CLIENT = "CLIENT"
    ADVISOR = "ADVISOR"
    OPERATIONS = "OPERATIONS"
    RISK_COMPLIANCE = "RISK_COMPLIANCE"
    PORTFOLIO_MANAGER = "PORTFOLIO_MANAGER"
    AUDITOR = "AUDITOR"
    SYSTEM_ADMIN = "SYSTEM_ADMIN"


class Principal(BaseModel):
    user_id: uuid.UUID
    role: RoleCode


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> Principal:
    """Identity taken from a valid signed access token (no database lookup)."""
    if credentials is None:
        raise _unauthorized()
    try:
        claims = decode_token(credentials.credentials, "access")
        return Principal(user_id=uuid.UUID(claims["sub"]), role=RoleCode(claims["role"]))
    except (jwt.PyJWTError, ValueError, KeyError):
        # Details stay server-side; the client only learns that authentication failed.
        logger.warning("Rejected invalid access token")
        raise _unauthorized() from None


async def get_current_user(
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> User:
    """Load the authenticated account from the database."""
    user = await session.get(User, principal.user_id)
    if user is None:
        logger.warning("Access token for unknown user")
        raise _unauthorized()
    return user


async def get_current_active_user(user: User = Depends(get_current_user)) -> User:
    if not user.is_active:
        logger.warning("Access attempt by deactivated user", extra={"user_id": str(user.id)})
        raise _unauthorized()
    return user


async def get_current_principal(user: User = Depends(get_current_active_user)) -> Principal:
    """Principal built from the database record (authoritative role)."""
    try:
        return Principal(user_id=user.id, role=RoleCode(user.role.code))
    except ValueError:
        logger.error("User has an unknown role code", extra={"user_id": str(user.id)})
        raise _unauthorized() from None


def require_roles(
    *allowed: RoleCode,
) -> Callable[..., Coroutine[Any, Any, Principal]]:
    """Dependency factory: 401 for inactive/unknown users, 403 unless the role is in `allowed`."""

    async def dependency(principal: Principal = Depends(get_current_principal)) -> Principal:
        if principal.role not in allowed:
            logger.warning("Forbidden", extra={"role": principal.role.value})
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
        return principal

    return dependency


# Role groups reused by the endpoints.
ALL_ROLES = tuple(RoleCode)
CLIENT_ROLES = (RoleCode.CLIENT,)
STAFF_ROLES = tuple(r for r in RoleCode if r is not RoleCode.CLIENT)
# CLIENT is deliberately excluded from master data until the client portal (Sub-Task 8)
# adds object-level "own data only" checks.
CLIENT_DATA_WRITERS = (RoleCode.ADVISOR, RoleCode.OPERATIONS, RoleCode.SYSTEM_ADMIN)
INSTRUMENT_WRITERS = (RoleCode.OPERATIONS, RoleCode.PORTFOLIO_MANAGER, RoleCode.SYSTEM_ADMIN)
ADMIN_ONLY = (RoleCode.SYSTEM_ADMIN,)
AUDIT_READERS = (RoleCode.AUDITOR, RoleCode.SYSTEM_ADMIN)
OPERATIONS_ROLES = (RoleCode.OPERATIONS, RoleCode.SYSTEM_ADMIN)
RISK_ROLES = (RoleCode.RISK_COMPLIANCE, RoleCode.SYSTEM_ADMIN)
# Valuation / performance readers. CLIENT and ADVISOR are further limited to their own data
# by `get_accessible_portfolio`.
PORTFOLIO_READERS = (
    RoleCode.CLIENT,
    RoleCode.ADVISOR,
    RoleCode.PORTFOLIO_MANAGER,
    RoleCode.RISK_COMPLIANCE,
    RoleCode.AUDITOR,
    RoleCode.SYSTEM_ADMIN,
)
PORTFOLIO_ANALYSTS = (
    RoleCode.PORTFOLIO_MANAGER,
    RoleCode.ADVISOR,
    RoleCode.RISK_COMPLIANCE,
    RoleCode.SYSTEM_ADMIN,
)

# Role guards, one per persona (each also admits SYSTEM_ADMIN where administration applies).
require_client = require_roles(RoleCode.CLIENT)
require_advisor = require_roles(RoleCode.ADVISOR)
require_operations = require_roles(*OPERATIONS_ROLES)
require_risk_compliance = require_roles(*RISK_ROLES)
require_portfolio_manager = require_roles(RoleCode.PORTFOLIO_MANAGER, RoleCode.SYSTEM_ADMIN)
require_auditor = require_roles(*AUDIT_READERS)
require_system_admin = require_roles(*ADMIN_ONLY)
