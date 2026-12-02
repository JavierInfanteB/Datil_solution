import uuid
from datetime import datetime

from app.core.auth import RoleCode
from app.schemas.common import ORMModel, StrictInput


class UserAdminRead(ORMModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: RoleCode
    is_active: bool
    created_at: datetime


class UserAdminUpdate(StrictInput):
    """Only role and activation can change here; credentials are never handled by this endpoint."""

    role: RoleCode | None = None
    is_active: bool | None = None
