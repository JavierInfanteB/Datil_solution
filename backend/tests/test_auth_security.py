"""Unit tests for authentication, cryptography, and RBAC authorization guards (RF-10, Security).

Covers:
- Salted bcrypt password hashing and verification
- Password length limits (rejection above 72 bytes)
- Constant-time dummy password verification (user enumeration defense)
- JWT access and refresh token creation and claims
- Token expiration and signature validation
- Token type validation ("access" vs "refresh")
- RBAC authorization guards and Principal identity enforcement
- Security HTTP headers and middleware
"""

import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException, status
from starlette.requests import Request
from starlette.responses import Response

from app.core.auth import (
    ALL_ROLES,
    AUDIT_READERS,
    CLIENT_ROLES,
    OPERATIONS_ROLES,
    RISK_ROLES,
    STAFF_ROLES,
    Principal,
    RoleCode,
    require_roles,
)
from app.core.config import get_settings
from app.core.security import (
    MAX_PASSWORD_BYTES,
    MIN_PASSWORD_LENGTH,
    SECURITY_HEADERS,
    SecurityHeadersMiddleware,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_dummy_password,
    verify_password,
)


# ====================================================================================
# 1. Password Hashing and Verification
# ====================================================================================


def test_hash_password_and_verify_success():
    password = "SuperSecurePassword123!"
    hashed = hash_password(password)
    assert hashed.startswith("$2b$12$")  # bcrypt cost factor 12
    assert hashed != password
    assert verify_password(password, hashed) is True


def test_verify_password_wrong_password():
    hashed = hash_password("CorrectPassword123!")
    assert verify_password("WrongPassword123!", hashed) is False


def test_verify_password_malformed_hash():
    assert verify_password("Password123!", "not_a_valid_bcrypt_hash") is False
    assert verify_password("Password123!", "") is False


def test_password_length_limits():
    valid_long = "A" * MAX_PASSWORD_BYTES
    hashed = hash_password(valid_long)
    assert verify_password(valid_long, hashed) is True

    too_long = "A" * (MAX_PASSWORD_BYTES + 1)
    with pytest.raises(ValueError, match="Password is too long"):
        hash_password(too_long)

    assert verify_password(too_long, hashed) is False


def test_verify_dummy_password_constant_time():
    # Should execute smoothly without raising any exception
    verify_dummy_password("SomeAttemptedPassword123!")


# ====================================================================================
# 2. JWT Issuance and Validation
# ====================================================================================


def test_create_and_decode_access_token(sample_user_id: uuid.UUID):
    role = RoleCode.PORTFOLIO_MANAGER.value
    email = "pm.test@datil.example"
    token, expires_at = create_access_token(sample_user_id, role, email)

    assert isinstance(token, str)
    assert expires_at > datetime.now(timezone.utc)

    claims = decode_token(token, "access")
    assert claims["sub"] == str(sample_user_id)
    assert claims["role"] == role
    assert claims["email"] == email
    assert claims["typ"] == "access"
    assert "jti" in claims
    assert "iat" in claims
    assert "exp" in claims


def test_create_and_decode_refresh_token(sample_user_id: uuid.UUID):
    role = RoleCode.ADVISOR.value
    email = "advisor.test@datil.example"
    token, expires_at = create_refresh_token(sample_user_id, role, email)

    assert isinstance(token, str)
    # Refresh token lifetime is in days
    assert expires_at > datetime.now(timezone.utc) + timedelta(days=1)

    claims = decode_token(token, "refresh")
    assert claims["sub"] == str(sample_user_id)
    assert claims["role"] == role
    assert claims["typ"] == "refresh"


def test_decode_token_wrong_type_rejected(sample_user_id: uuid.UUID):
    # An access token decoded expecting a refresh token must raise ValueError
    token, _ = create_access_token(sample_user_id, RoleCode.CLIENT.value, "client@test.com")
    with pytest.raises(ValueError, match="wrong token type"):
        decode_token(token, "refresh")


def test_decode_token_expired(sample_user_id: uuid.UUID):
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expired_time = now - timedelta(minutes=10)
    claims = {
        "sub": str(sample_user_id),
        "role": RoleCode.CLIENT.value,
        "email": "client@test.com",
        "typ": "access",
        "iat": expired_time - timedelta(minutes=15),
        "exp": expired_time,
        "jti": uuid.uuid4().hex,
    }
    expired_token = jwt.encode(
        claims,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(jwt.PyJWTError):
        decode_token(expired_token, "access")


def test_decode_token_tampered_signature(sample_user_id: uuid.UUID):
    claims = {
        "sub": str(sample_user_id),
        "role": RoleCode.SYSTEM_ADMIN.value,
        "email": "admin@test.com",
        "typ": "access",
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
        "jti": uuid.uuid4().hex,
    }
    # Sign with a fake untrusted secret
    tampered_token = jwt.encode(claims, "fake-secret-key-that-does-not-match", algorithm="HS256")
    with pytest.raises(jwt.PyJWTError):
        decode_token(tampered_token, "access")


# ====================================================================================
# 3. RBAC Roles & Authorization Guards
# ====================================================================================


def test_all_seven_personas_defined():
    expected_roles = {
        "CLIENT",
        "ADVISOR",
        "OPERATIONS",
        "RISK_COMPLIANCE",
        "PORTFOLIO_MANAGER",
        "AUDITOR",
        "SYSTEM_ADMIN",
    }
    actual_roles = {r.value for r in RoleCode}
    assert actual_roles == expected_roles
    assert len(ALL_ROLES) == 7


def test_role_groups_coherence():
    assert RoleCode.CLIENT in CLIENT_ROLES
    assert RoleCode.CLIENT not in STAFF_ROLES
    assert RoleCode.OPERATIONS in OPERATIONS_ROLES
    assert RoleCode.SYSTEM_ADMIN in OPERATIONS_ROLES
    assert RoleCode.RISK_COMPLIANCE in RISK_ROLES
    assert RoleCode.AUDITOR in AUDIT_READERS


@pytest.mark.asyncio
async def test_require_roles_allows_permitted_role(sample_user_id: uuid.UUID):
    guard = require_roles(RoleCode.OPERATIONS, RoleCode.SYSTEM_ADMIN)
    principal = Principal(user_id=sample_user_id, role=RoleCode.OPERATIONS)

    result = await guard(principal=principal)
    assert result == principal


@pytest.mark.asyncio
async def test_require_roles_forbids_unauthorized_role(sample_user_id: uuid.UUID):
    guard = require_roles(RoleCode.RISK_COMPLIANCE, RoleCode.SYSTEM_ADMIN)
    client_principal = Principal(user_id=sample_user_id, role=RoleCode.CLIENT)

    with pytest.raises(HTTPException) as exc_info:
        await guard(principal=client_principal)
    assert exc_info.value.status_code == status.HTTP_403_FORBIDDEN
    assert exc_info.value.detail == "Forbidden"


# ====================================================================================
# 4. Security Headers Middleware
# ====================================================================================


def test_security_headers_dictionary():
    assert SECURITY_HEADERS["X-Content-Type-Options"] == "nosniff"
    assert SECURITY_HEADERS["X-Frame-Options"] == "DENY"
    assert SECURITY_HEADERS["Referrer-Policy"] == "no-referrer"
    assert SECURITY_HEADERS["Cache-Control"] == "no-store"
    assert "Strict-Transport-Security" in SECURITY_HEADERS


@pytest.mark.asyncio
async def test_security_headers_middleware_application():
    middleware = SecurityHeadersMiddleware(app=None)

    async def dummy_call_next(req: Request) -> Response:
        return Response(content="OK", status_code=200)

    # Use a dummy scope for Starlette request
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/health",
        "headers": [],
    }
    request = Request(scope)
    response = await middleware.dispatch(request, dummy_call_next)

    for header_name, expected_value in SECURITY_HEADERS.items():
        assert response.headers.get(header_name.lower()) == expected_value
