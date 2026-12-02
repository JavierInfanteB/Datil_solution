"""Position reconciliation endpoints (RF-02). Restricted to OPERATIONS and SYSTEM_ADMIN."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import Limit, Offset, paginate
from app.core.auth import OPERATIONS_ROLES, Principal, require_roles
from app.db.session import get_session
from app.models import Alert
from app.models.enums import AlertSeverity, AlertStatus, AlertType
from app.schemas.common import Page
from app.schemas.reconciliation import (
    ReconciliationReportRead,
    ReconciliationRunRequest,
    ReconciliationRunResult,
)
from app.services.reconciliation_service import PortfolioNotFoundError, ReconciliationService

router = APIRouter(prefix="/reconciliation", tags=["reconciliation"])


@router.post("/run", response_model=ReconciliationRunResult, summary="Reconcile one portfolio or all of them")
async def run_reconciliation(
    request: Request,
    payload: ReconciliationRunRequest | None = None,
    principal: Principal = Depends(require_roles(*OPERATIONS_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> ReconciliationRunResult:
    try:
        return await ReconciliationService(session).run(
            payload.portfolio_id if payload else None,
            actor_id=principal.user_id,
            actor_role=principal.role.value,
            request=request,
        )
    except PortfolioNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found") from None


@router.get(
    "/reports",
    response_model=Page[ReconciliationReportRead],
    summary="Reconciliation exceptions (alerts of type RECONCILIATION_EXCEPTION)",
    dependencies=[Depends(require_roles(*OPERATIONS_ROLES))],
)
async def list_reports(
    portfolio_id: uuid.UUID | None = None,
    alert_status: Annotated[AlertStatus | None, Query(alias="status")] = None,
    severity: AlertSeverity | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
    session: AsyncSession = Depends(get_session),
) -> Page[ReconciliationReportRead]:
    stmt = (
        select(Alert)
        .where(Alert.alert_type == AlertType.RECONCILIATION_EXCEPTION)
        .order_by(Alert.created_at.desc(), Alert.id)
    )
    if portfolio_id:
        stmt = stmt.where(Alert.portfolio_id == portfolio_id)
    if alert_status:
        stmt = stmt.where(Alert.status == alert_status)
    if severity:
        stmt = stmt.where(Alert.severity == severity)
    rows, total = await paginate(session, stmt, limit, offset)
    return Page(
        items=[ReconciliationReportRead.model_validate(r) for r in rows], total=total, limit=limit, offset=offset
    )
