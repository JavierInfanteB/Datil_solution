import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import not_found
from app.core.auth import (
    CLIENT_ROLES,
    STAFF_ROLES,
    Principal,
    RoleCode,
    get_current_principal,
    require_roles,
)
from app.db.session import get_session
from app.models import Portfolio, ValuationPosition, ValuationSnapshot
from app.services.risk_exposure import load_portfolio_context
from app.services.risk_service import client_in_scope
from app.schemas.valuation import (
    PositionValuationRead,
    ValuationPositionsRead,
    ValuationRunRequest,
    ValuationSummaryRead,
)
from app.services.valuation_service import (
    PortfolioNotFoundError,
    SnapshotExistsError,
    SnapshotNotFoundError,
    ValuationFailedError,
    ValuationService,
)

router = APIRouter(prefix="/valuation", tags=["valuation"])

VALUATION_OPERATORS = (RoleCode.OPERATIONS, RoleCode.SYSTEM_ADMIN)
VALUATION_READERS = (*STAFF_ROLES, *CLIENT_ROLES)


@router.post(
    "/run",
    response_model=ValuationSummaryRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*VALUATION_OPERATORS))],
)
async def run_valuation(
    payload: ValuationRunRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_session),
) -> ValuationSummaryRead:
    """Execute mark-to-market valuation run for a portfolio at a specific cut-off date (RF-03)."""
    service = ValuationService(session)
    try:
        return await service.run(
            payload.portfolio_id,
            payload.cut_off_date,
            actor_id=principal.user_id,
            actor_role=principal.role.value,
            request=request,
        )
    except PortfolioNotFoundError:
        raise not_found("Portfolio not found")
    except SnapshotExistsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Valuation snapshot already exists for this portfolio, cut-off date and methodology version",
        )
    except ValuationFailedError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Valuation failed: {exc}",
        )


async def _ensure_in_scope(session: AsyncSession, portfolio_id: uuid.UUID, principal: Principal) -> None:
    """CLIENT / ADVISOR only reach their own portfolios; out-of-scope ids answer 404."""
    context = await load_portfolio_context(session, portfolio_id)
    if context is not None and not client_in_scope(context[1], principal):
        raise not_found("Portfolio not found")


@router.get("/portfolio/{portfolio_id}/summary", response_model=ValuationSummaryRead)
async def get_valuation_summary(
    portfolio_id: uuid.UUID,
    as_of: date | None = Query(default=None, description="Cut-off date (defaults to latest available)"),
    principal: Principal = Depends(require_roles(*VALUATION_READERS)),
    session: AsyncSession = Depends(get_session),
) -> ValuationSummaryRead:
    """Get valuation summary snapshot for a portfolio (RF-03, RF-09)."""
    await _ensure_in_scope(session, portfolio_id, principal)
    service = ValuationService(session)
    try:
        return await service.summary(portfolio_id, as_of)
    except PortfolioNotFoundError:
        raise not_found("Portfolio not found")
    except SnapshotNotFoundError:
        raise not_found("No valuation snapshot found for the specified portfolio and date")


@router.get("/portfolio/{portfolio_id}/positions", response_model=ValuationPositionsRead)
async def get_valuation_positions(
    portfolio_id: uuid.UUID,
    as_of: date | None = Query(default=None, description="Cut-off date (defaults to latest available)"),
    principal: Principal = Depends(require_roles(*VALUATION_READERS)),
    session: AsyncSession = Depends(get_session),
) -> ValuationPositionsRead:
    """Get detailed valued positions breakdown for a valuation snapshot (RF-03)."""
    await _ensure_in_scope(session, portfolio_id, principal)
    service = ValuationService(session)
    try:
        return await service.positions(portfolio_id, as_of)
    except PortfolioNotFoundError:
        raise not_found("Portfolio not found")
    except SnapshotNotFoundError:
        raise not_found("No valuation snapshot found for the specified portfolio and date")
