import uuid
from datetime import datetime
from typing import Annotated

from pydantic import Field

from app.models.enums import ClientSegment, ClientStatus
from app.schemas.common import ORMModel, StrictInput


class ClientCreate(StrictInput):
    client_code: Annotated[str, Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9\-_]+$")]
    first_name: Annotated[str, Field(min_length=1, max_length=150)]
    last_name: Annotated[str, Field(min_length=1, max_length=150)]
    # Write-only PII: accepted on input, never returned in responses.
    tax_id: Annotated[str | None, Field(min_length=5, max_length=50, pattern=r"^[A-Za-z0-9]+$")] = None
    segment: ClientSegment
    status: ClientStatus = ClientStatus.ACTIVE
    user_id: uuid.UUID | None = None
    advisor_id: uuid.UUID | None = None


class ClientUpdate(StrictInput):
    first_name: Annotated[str | None, Field(min_length=1, max_length=150)] = None
    last_name: Annotated[str | None, Field(min_length=1, max_length=150)] = None
    tax_id: Annotated[str | None, Field(min_length=5, max_length=50, pattern=r"^[A-Za-z0-9]+$")] = None
    segment: ClientSegment | None = None
    status: ClientStatus | None = None
    user_id: uuid.UUID | None = None
    advisor_id: uuid.UUID | None = None


class ClientRead(ORMModel):
    id: uuid.UUID
    client_code: str
    first_name: str
    last_name: str
    segment: ClientSegment
    status: ClientStatus
    user_id: uuid.UUID | None
    advisor_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
