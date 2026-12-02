import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from app.core.auth import RoleCode
from app.schemas.common import ORMModel, StrictInput

# bcrypt hashes at most 72 bytes; the service re-checks the byte length (UTF-8).
Password = Annotated[str, Field(min_length=1, max_length=72)]
NewPassword = Annotated[str, Field(min_length=12, max_length=72)]


class LoginRequest(StrictInput):
    email: Annotated[str, Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+$")]
    password: Password


class RefreshRequest(StrictInput):
    refresh_token: Annotated[str, Field(min_length=20, max_length=4096)]


class ChangePasswordRequest(StrictInput):
    current_password: Password
    new_password: NewPassword


class UserRead(ORMModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: RoleCode
    is_active: bool


class TokenResponse(ORMModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    access_expires_at: datetime
    refresh_expires_at: datetime
    user: UserRead
