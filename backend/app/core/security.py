"""Security primitives: secure HTTP headers, bcrypt password hashing and JWT issuance/validation."""

import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import bcrypt
import jwt
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import get_settings

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
}

# bcrypt only considers the first 72 bytes; longer inputs are rejected instead of truncated.
MAX_PASSWORD_BYTES = 72
MIN_PASSWORD_LENGTH = 12

TokenType = Literal["access", "refresh"]


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response


# ------------------------------------------------------------------------------ passwords
def hash_password(password: str) -> str:
    """Return a salted bcrypt hash (cost factor 12)."""
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        raise ValueError("Password is too long")
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time bcrypt verification; malformed input or hashes never raise."""
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(raw, password_hash.encode("ascii"))
    except (ValueError, TypeError):
        return False


# Used to equalise response time when the e-mail does not exist (prevents user enumeration).
_DUMMY_HASH = hash_password(secrets.token_urlsafe(32))


def verify_dummy_password(password: str) -> None:
    verify_password(password, _DUMMY_HASH)


# ------------------------------------------------------------------------------------ JWT
def _create_token(
    token_type: TokenType, user_id: uuid.UUID, role: str, email: str, lifetime: timedelta
) -> tuple[str, datetime]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + lifetime
    claims: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "email": email,
        "typ": token_type,
        "iat": now,
        "exp": expires_at,
        "jti": uuid.uuid4().hex,
    }
    token = jwt.encode(claims, settings.jwt_secret_key.get_secret_value(), algorithm=settings.jwt_algorithm)
    return token, expires_at


def create_access_token(user_id: uuid.UUID, role: str, email: str) -> tuple[str, datetime]:
    lifetime = timedelta(minutes=get_settings().access_token_expire_minutes)
    return _create_token("access", user_id, role, email, lifetime)


def create_refresh_token(user_id: uuid.UUID, role: str, email: str) -> tuple[str, datetime]:
    lifetime = timedelta(days=get_settings().refresh_token_expire_days)
    return _create_token("refresh", user_id, role, email, lifetime)


def decode_token(token: str, expected_type: TokenType) -> dict[str, Any]:
    """Validate signature, expiry and token type. Raises `jwt.PyJWTError`/`ValueError`."""
    settings = get_settings()
    claims = jwt.decode(
        token,
        settings.jwt_secret_key.get_secret_value(),
        algorithms=[settings.jwt_algorithm],
        options={"require": ["exp", "sub", "typ"]},
    )
    if claims.get("typ") != expected_type:
        raise ValueError("wrong token type")
    return claims
