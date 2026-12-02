import uuid
from datetime import datetime
from typing import Any

from app.models.enums import AuditAction, AuditStatus
from app.schemas.common import ORMModel


class AuditLogRead(ORMModel):
    id: uuid.UUID
    timestamp: datetime
    actor_id: uuid.UUID | None
    actor_role: str | None
    ip_address: str | None
    action: AuditAction
    entity_name: str
    entity_id: str | None
    before_payload: dict[str, Any] | None
    after_payload: dict[str, Any] | None
    calculation_inputs_snapshot: dict[str, Any] | None
    status: AuditStatus
