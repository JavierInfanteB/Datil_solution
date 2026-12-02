import csv
import io
import json
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import Limit, Offset, commit, not_found, paginate
from app.core.auth import AUDIT_READERS, Principal, require_roles
from app.db.session import get_session
from app.models import AuditLog
from app.models.enums import AuditAction, AuditStatus
from app.schemas.audit import AuditLogRead
from app.schemas.common import Page
from app.services import audit_service

router = APIRouter(prefix="/audit-logs", tags=["audit"])

# Hard cap so a single export cannot exhaust memory.
MAX_EXPORT_ROWS = 10_000

CSV_COLUMNS = [
    "id",
    "timestamp",
    "actor_id",
    "actor_role",
    "ip_address",
    "action",
    "entity_name",
    "entity_id",
    "status",
    "before_payload",
    "after_payload",
    "calculation_inputs_snapshot",
]


class AuditFilters:
    """Query parameters shared by the search and export endpoints."""

    def __init__(
        self,
        date_from: Annotated[datetime | None, Query(description="Inclusive lower bound (ISO 8601)")] = None,
        date_to: Annotated[datetime | None, Query(description="Inclusive upper bound (ISO 8601)")] = None,
        action: AuditAction | None = None,
        entity_name: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
        entity_id: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
        actor_id: uuid.UUID | None = None,
        actor_role: Annotated[str | None, Query(min_length=1, max_length=50)] = None,
        audit_status: Annotated[AuditStatus | None, Query(alias="status")] = None,
    ) -> None:
        if date_from and date_to and date_from > date_to:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="date_from must not be after date_to",
            )
        self.date_from = date_from
        self.date_to = date_to
        self.action = action
        self.entity_name = entity_name
        self.entity_id = entity_id
        self.actor_id = actor_id
        self.actor_role = actor_role
        self.status = audit_status

    def apply(self, stmt: Select) -> Select:
        if self.date_from:
            stmt = stmt.where(AuditLog.timestamp >= self.date_from)
        if self.date_to:
            stmt = stmt.where(AuditLog.timestamp <= self.date_to)
        if self.action:
            stmt = stmt.where(AuditLog.action == self.action)
        if self.entity_name:
            stmt = stmt.where(AuditLog.entity_name == self.entity_name)
        if self.entity_id:
            stmt = stmt.where(AuditLog.entity_id == self.entity_id)
        if self.actor_id:
            stmt = stmt.where(AuditLog.actor_id == self.actor_id)
        if self.actor_role:
            stmt = stmt.where(AuditLog.actor_role == self.actor_role)
        if self.status:
            stmt = stmt.where(AuditLog.status == self.status)
        return stmt

    def describe(self) -> dict[str, str]:
        raw = {
            "date_from": self.date_from,
            "date_to": self.date_to,
            "action": self.action,
            "entity_name": self.entity_name,
            "entity_id": self.entity_id,
            "actor_id": self.actor_id,
            "actor_role": self.actor_role,
            "status": self.status,
        }
        return {k: str(v) for k, v in raw.items() if v is not None}


def _csv_cell(value: object) -> str:
    """Render a cell, neutralising spreadsheet formula injection (CWE-1236)."""
    if value is None:
        return ""
    if isinstance(value, dict):
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    else:
        text = str(getattr(value, "value", value))
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _render_csv(rows: list[AuditLog]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for row in rows:
        writer.writerow([_csv_cell(getattr(row, column)) for column in CSV_COLUMNS])
    return buffer.getvalue()


@router.get("", response_model=Page[AuditLogRead])
async def search_audit_logs(
    filters: AuditFilters = Depends(),
    limit: Limit = 50,
    offset: Offset = 0,
    _: Principal = Depends(require_roles(*AUDIT_READERS)),
    session: AsyncSession = Depends(get_session),
) -> Page[AuditLogRead]:
    stmt = filters.apply(select(AuditLog)).order_by(AuditLog.timestamp.desc(), AuditLog.id)
    rows, total = await paginate(session, stmt, limit, offset)
    return Page(
        items=[AuditLogRead.model_validate(r) for r in rows], total=total, limit=limit, offset=offset
    )


@router.get("/export")
async def export_audit_logs(
    request: Request,
    filters: AuditFilters = Depends(),
    export_format: Annotated[str, Query(alias="format", pattern="^(csv|json)$")] = "csv",
    principal: Principal = Depends(require_roles(*AUDIT_READERS)),
    session: AsyncSession = Depends(get_session),
) -> Response:
    stmt = (
        filters.apply(select(AuditLog))
        .order_by(AuditLog.timestamp.desc(), AuditLog.id)
        .limit(MAX_EXPORT_ROWS + 1)
    )
    rows = list((await session.execute(stmt)).scalars().all())
    if len(rows) > MAX_EXPORT_ROWS:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Export exceeds {MAX_EXPORT_ROWS} rows; narrow the filters",
        )

    # Exports of the audit trail are themselves audited.
    await audit_service.record(
        session,
        action=AuditAction.EXPORT,
        entity_name="AuditLog",
        actor_id=principal.user_id,
        actor_role=principal.role.value,
        request=request,
        after={"format": export_format, "rows": len(rows), "filters": filters.describe()},
    )
    await commit(session)

    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    if export_format == "json":
        body = json.dumps(
            [AuditLogRead.model_validate(r).model_dump(mode="json") for r in rows],
            ensure_ascii=False,
        )
        media_type = "application/json"
    else:
        body = _render_csv(rows)
        media_type = "text/csv; charset=utf-8"
    return Response(
        content=body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="audit-logs-{stamp}.{export_format}"'},
    )


@router.get("/{log_id}", response_model=AuditLogRead)
async def get_audit_log(
    log_id: uuid.UUID,
    _: Principal = Depends(require_roles(*AUDIT_READERS)),
    session: AsyncSession = Depends(get_session),
) -> AuditLog:
    entry = await session.get(AuditLog, log_id)
    if entry is None:
        raise not_found()
    return entry
