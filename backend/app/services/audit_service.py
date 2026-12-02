"""Immutable audit trail (RF-10).

Rows are only ever inserted; UPDATE/DELETE/TRUNCATE are rejected by database triggers
(see the initial migration). Writing is done through the caller's session, so an audit
row commits atomically with the change it describes. Use `commit=True` for events that
must persist even though the request itself fails (e.g. a rejected login).
"""

import enum
import logging
import uuid
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog
from app.models.enums import AuditAction, AuditStatus

logger = logging.getLogger(__name__)

REDACTED = "***"
# Keys whose values never reach the audit trail (credentials, tokens, PII).
SENSITIVE_KEYS = frozenset(
    {
        "password",
        "password_hash",
        "current_password",
        "new_password",
        "access_token",
        "refresh_token",
        "token",
        "secret",
        "tax_id",
    }
)


def client_ip(request: Request | None) -> str | None:
    """Peer address of the TCP connection.

    `X-Forwarded-For` is deliberately ignored: it is client-controlled and would let a caller
    forge the recorded address. Behind a trusted reverse proxy, configure the ASGI server's
    proxy-header handling (with an explicit trusted-proxy list) instead.
    """
    if request is None or request.client is None:
        return None
    return request.client.host[:45]


def _json_safe(value: Any) -> Any:
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (Decimal, uuid.UUID, datetime, date)):
        return jsonable_encoder(value)
    return value


def redact(payload: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """JSON-safe copy of `payload` with sensitive values masked (recursively)."""
    if payload is None:
        return None

    def clean(value: Any) -> Any:
        if isinstance(value, Mapping):
            return {
                str(k): (REDACTED if str(k).lower() in SENSITIVE_KEYS else clean(v))
                for k, v in value.items()
            }
        if isinstance(value, (list, tuple, set)):
            return [clean(v) for v in value]
        return _json_safe(value)

    return clean(payload)


def snapshot(entity: Any) -> dict[str, Any]:
    """Column values of a SQLAlchemy entity (without triggering lazy loads), redacted."""
    mapper = sa_inspect(entity).mapper
    state = sa_inspect(entity)
    values = {
        attr.key: getattr(entity, attr.key)
        for attr in mapper.column_attrs
        if attr.key not in state.unloaded
    }
    return redact(values) or {}


def diff(
    before: Mapping[str, Any] | None, after: Mapping[str, Any] | None
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Reduce two snapshots to the fields that actually changed."""
    if before is None or after is None:
        return before and dict(before), after and dict(after)
    changed = [k for k in before.keys() | after.keys() if before.get(k) != after.get(k)]
    return (
        {k: before[k] for k in changed if k in before},
        {k: after[k] for k in changed if k in after},
    )


async def record(
    session: AsyncSession,
    *,
    action: AuditAction,
    entity_name: str,
    entity_id: str | uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    actor_role: str | None = None,
    request: Request | None = None,
    before: Mapping[str, Any] | None = None,
    after: Mapping[str, Any] | None = None,
    calculation_inputs: Mapping[str, Any] | None = None,
    status: AuditStatus = AuditStatus.SUCCESS,
    only_changes: bool = False,
    commit: bool = False,
) -> AuditLog:
    """Append an audit event.

    `before`/`after` are redacted automatically. With `only_changes=True` (UPDATE events)
    the payloads are reduced to the changed fields, i.e. a before/after diff.
    """
    before_payload, after_payload = redact(before), redact(after)
    if only_changes:
        before_payload, after_payload = diff(before_payload, after_payload)

    entry = AuditLog(
        actor_id=actor_id,
        actor_role=actor_role,
        ip_address=client_ip(request),
        action=action,
        entity_name=entity_name[:100],
        entity_id=None if entity_id is None else str(entity_id)[:100],
        before_payload=before_payload,
        after_payload=after_payload,
        calculation_inputs_snapshot=redact(calculation_inputs),
        status=status,
    )
    session.add(entry)
    if commit:
        await session.commit()
    else:
        await session.flush()
    return entry
