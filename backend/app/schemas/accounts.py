import uuid
from datetime import datetime
from typing import Annotated

from pydantic import Field

from app.models.enums import AccountStatus, AccountType
from app.schemas.common import ORMModel, StrictInput


class AccountCreate(StrictInput):
    client_id: uuid.UUID
    account_number: Annotated[str, Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9\-_]+$")]
    account_type: AccountType
    status: AccountStatus = AccountStatus.ACTIVE
    opened_at: datetime | None = None


class AccountUpdate(StrictInput):
    account_type: AccountType | None = None
    status: AccountStatus | None = None
    opened_at: datetime | None = None


class AccountRead(ORMModel):
    id: uuid.UUID
    client_id: uuid.UUID
    account_number: str
    account_type: AccountType
    status: AccountStatus
    opened_at: datetime | None
    created_at: datetime
    updated_at: datetime
