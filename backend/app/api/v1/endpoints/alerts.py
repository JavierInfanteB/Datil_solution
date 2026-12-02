"""Alert notification center (RF-11): list, inspect and drive the alert lifecycle.

OPEN -> ACKNOWLEDGED -> RESOLVED, or OPEN/ACKNOWLEDGED -> OVERRIDDEN (accepted exception).
CLIENT users only see alerts of their own portfolios and ADVISOR users only those of their own
clients; anything outside that scope answers 404 so its existence is not revealed.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import Limit, Offset, commit, not_found, paginate
from app.core.auth import ALL_ROLES, Principal, RoleCode, require_roles
from app.db.session import get_session
from app.models import Account, Alert, Client, Portfolio
from app.models.enums import AlertSeverity, AlertStatus, AlertType, AuditAction
from app.schemas.alerts import (
    ACTIVE_STATUSES,
    CLOSED_STATUSES,
    SLA_HOURS,
    AlertAcknowledge,
    AlertOverride,
    AlertRead,
    AlertResolve,
    AlertSummary,
    AlertUpdate,
)
from app.schemas.common import Page
from app.services import audit_service

router = APIRouter(prefix="/alerts", tags=["alerts"])

# Everyone can read/acknowledge what is in their scope; AUDITOR is read-only.
ALERT_READERS = ALL_ROLES
ALERT_ACKNOWLEDGERS = tuple(r for r in RoleCode if r is not RoleCode.AUDITOR)
# Management of the lifecycle is a staff duty (clients only acknowledge).
ALERT_MANAGERS = tuple(r for r in RoleCode if r not in (RoleCode.CLIENT, RoleCode.AUDITOR))
ALERT_OVERRIDERS = (RoleCode.ADVISOR, RoleCode.RISK_COMPLIANCE, RoleCode.SYSTEM_ADMIN)


def _scope(principal: Principal) -> list[ColumnElement[bool]]:
    if principal.role is RoleCode.CLIENT:
        return [Client.user_id == principal.user_id]
    if principal.role is RoleCode.ADVISOR:
        return [Client.advisor_id == principal.user_id]
    return []


def _scoped(stmt: Any, principal: Principal) -> Any:
    return (
        stmt.join(Portfolio, Portfolio.id == Alert.portfolio_id)
        .join(Account, Account.id == Portfolio.account_id)
        .join(Client, Client.id == Account.client_id)
        .where(*_scope(principal))
    )


async def _load(
    session: AsyncSession, alert_id: uuid.UUID, principal: Principal, *, lock: bool = False
) -> Alert:
    stmt = _scoped(select(Alert), principal).where(Alert.id == alert_id)
    if lock:
        stmt = stmt.with_for_update(of=Alert)
    alert = await session.scalar(stmt)
    if alert is None:
        raise not_found()
    return alert


def _conflict(alert: Alert) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=f"Alert is {alert.status.value} and cannot make this transition",
    )


@router.get("", response_model=Page[AlertRead])
async def list_alerts(
    alert_status: AlertStatus | None = Query(default=None, alias="status"),
    severity: AlertSeverity | None = None,
    alert_type: AlertType | None = None,
    portfolio_id: uuid.UUID | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
    principal: Principal = Depends(require_roles(*ALERT_READERS)),
    session: AsyncSession = Depends(get_session),
) -> Page[AlertRead]:
    stmt = _scoped(select(Alert), principal).order_by(Alert.created_at.desc(), Alert.id)
    if alert_status:
        stmt = stmt.where(Alert.status == alert_status)
    if severity:
        stmt = stmt.where(Alert.severity == severity)
    if alert_type:
        stmt = stmt.where(Alert.alert_type == alert_type)
    if portfolio_id:
        stmt = stmt.where(Alert.portfolio_id == portfolio_id)
    rows, total = await paginate(session, stmt, limit, offset)
    return Page(items=[AlertRead.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)


# Declared before "/{alert_id}" so "summary" is never parsed as an id.
@router.get("/summary", response_model=AlertSummary)
async def alert_summary(
    principal: Principal = Depends(require_roles(*ALERT_READERS)),
    session: AsyncSession = Depends(get_session),
) -> AlertSummary:
    rows = (
        await session.execute(
            _scoped(
                select(Alert.status, Alert.severity, Alert.alert_type, Alert.created_at, Alert.resolved_at),
                principal,
            )
        )
    ).all()

    now = datetime.now(UTC)
    by_status = dict.fromkeys(AlertStatus, 0)
    by_severity = dict.fromkeys(AlertSeverity, 0)
    by_type = dict.fromkeys(AlertType, 0)
    active = breached = 0
    for alert_status, severity, alert_type, created_at, resolved_at in rows:
        by_status[alert_status] += 1
        if alert_status in ACTIVE_STATUSES:
            active += 1
            by_severity[severity] += 1
            by_type[alert_type] += 1
        reference = resolved_at if alert_status in CLOSED_STATUSES and resolved_at is not None else now
        due = created_at.timestamp() + SLA_HOURS[severity] * 3600
        if reference.timestamp() > due:
            breached += 1
    return AlertSummary(
        total=len(rows),
        active=active,
        by_status=by_status,
        by_severity=by_severity,
        by_type=by_type,
        sla_breached=breached,
    )


@router.get("/{alert_id}", response_model=AlertRead)
async def get_alert(
    alert_id: uuid.UUID,
    principal: Principal = Depends(require_roles(*ALERT_READERS)),
    session: AsyncSession = Depends(get_session),
) -> AlertRead:
    return AlertRead.model_validate(await _load(session, alert_id, principal))


@router.patch("/{alert_id}", response_model=AlertRead)
async def update_alert(
    alert_id: uuid.UUID,
    payload: AlertUpdate,
    request: Request,
    principal: Principal = Depends(require_roles(*ALERT_MANAGERS)),
    session: AsyncSession = Depends(get_session),
) -> AlertRead:
    alert = await _load(session, alert_id, principal, lock=True)
    before = audit_service.snapshot(alert)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(alert, field, value)
    await audit_service.record(
        session,
        action=AuditAction.UPDATE,
        entity_name="Alert",
        entity_id=alert.id,
        actor_id=principal.user_id,
        actor_role=principal.role.value,
        request=request,
        before=before,
        after=audit_service.snapshot(alert),
        only_changes=True,
    )
    await commit(session)
    return AlertRead.model_validate(alert)


@router.post("/{alert_id}/acknowledge", response_model=AlertRead)
async def acknowledge_alert(
    alert_id: uuid.UUID,
    request: Request,
    payload: AlertAcknowledge | None = None,
    principal: Principal = Depends(require_roles(*ALERT_ACKNOWLEDGERS)),
    session: AsyncSession = Depends(get_session),
) -> AlertRead:
    alert = await _load(session, alert_id, principal, lock=True)
    if alert.status is not AlertStatus.OPEN:
        raise _conflict(alert)
    before = audit_service.snapshot(alert)
    alert.status = AlertStatus.ACKNOWLEDGED
    await audit_service.record(
        session,
        action=AuditAction.UPDATE,
        entity_name="Alert",
        entity_id=alert.id,
        actor_id=principal.user_id,
        actor_role=principal.role.value,
        request=request,
        before=before,
        after={**audit_service.snapshot(alert), "acknowledgement_note": payload.note if payload else None},
        only_changes=True,
    )
    await commit(session)
    return AlertRead.model_validate(alert)


@router.post("/{alert_id}/resolve", response_model=AlertRead)
async def resolve_alert(
    alert_id: uuid.UUID,
    payload: AlertResolve,
    request: Request,
    principal: Principal = Depends(require_roles(*ALERT_MANAGERS)),
    session: AsyncSession = Depends(get_session),
) -> AlertRead:
    alert = await _load(session, alert_id, principal, lock=True)
    if alert.status not in ACTIVE_STATUSES:
        raise _conflict(alert)
    before = audit_service.snapshot(alert)
    alert.status = AlertStatus.RESOLVED
    alert.resolution_notes = payload.resolution_notes
    alert.resolved_by = principal.user_id
    alert.resolved_at = datetime.now(UTC)
    await audit_service.record(
        session,
        action=AuditAction.UPDATE,
        entity_name="Alert",
        entity_id=alert.id,
        actor_id=principal.user_id,
        actor_role=principal.role.value,
        request=request,
        before=before,
        after=audit_service.snapshot(alert),
        only_changes=True,
    )
    await commit(session)
    return AlertRead.model_validate(alert)


@router.post("/{alert_id}/override", response_model=AlertRead)
async def override_alert(
    alert_id: uuid.UUID,
    payload: AlertOverride,
    request: Request,
    principal: Principal = Depends(require_roles(*ALERT_OVERRIDERS)),
    session: AsyncSession = Depends(get_session),
) -> AlertRead:
    """Accept the exception behind an alert: needs a written justification and client consent."""
    alert = await _load(session, alert_id, principal, lock=True)
    if alert.status not in ACTIVE_STATUSES:
        raise _conflict(alert)
    before = audit_service.snapshot(alert)
    alert.status = AlertStatus.OVERRIDDEN
    alert.resolution_notes = payload.justification
    alert.resolved_by = principal.user_id
    alert.resolved_at = datetime.now(UTC)
    await audit_service.record(
        session,
        action=AuditAction.SUITABILITY_OVERRIDE,
        entity_name="Alert",
        entity_id=alert.id,
        actor_id=principal.user_id,
        actor_role=principal.role.value,
        request=request,
        before=before,
        after={
            **audit_service.snapshot(alert),
            "client_consent_acknowledged": payload.client_consent_acknowledged,
        },
        only_changes=True,
    )
    await commit(session)
    return AlertRead.model_validate(alert)
