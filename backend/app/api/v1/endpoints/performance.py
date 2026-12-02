import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import not_found
from app.core.auth import CLIENT_ROLES, STAFF_ROLES, Principal, require_roles
from app.db.session import get_session
from app.models import Portfolio
from app.services.risk_exposure import load_portfolio_context
from app.services.risk_service import client_in_scope
from app.schemas.performance import (
    PerformanceMetrics,
    PerformancePeriod,
    PortfolioComparison,
)
from app.services.finance_math import ValuationDataError
from app.services.performance_service import (
    InvalidPeriodError,
    PerformanceService,
)

router = APIRouter(prefix="/performance", tags=["performance"])

PERFORMANCE_READERS = (*STAFF_ROLES, *CLIENT_ROLES)


async def _scoped_portfolio(session: AsyncSession, portfolio_id: uuid.UUID, principal: Principal) -> Portfolio:
    """CLIENT / ADVISOR only reach their own portfolios; out-of-scope ids answer 404."""
    context = await load_portfolio_context(session, portfolio_id)
    if context is None or not client_in_scope(context[1], principal):
        raise not_found("Portfolio not found")
    return context[0]


@router.get("/portfolio/{portfolio_id}", response_model=PerformanceMetrics)
async def get_portfolio_performance(
    portfolio_id: uuid.UUID,
    period: PerformancePeriod = Query(default=PerformancePeriod.YTD, description="Performance evaluation period"),
    end_date: date | None = Query(default=None, description="End date for the period (defaults to today)"),
    start_date: date | None = Query(default=None, description="Start date (required only when period is CUSTOM)"),
    principal: Principal = Depends(require_roles(*PERFORMANCE_READERS)),
    session: AsyncSession = Depends(get_session),
) -> PerformanceMetrics:
    """Calculate TWR, MWR/XIRR, absolute P&L and benchmark comparison for a portfolio (RF-04)."""
    portfolio = await _scoped_portfolio(session, portfolio_id, principal)

    effective_end = end_date or datetime.now(UTC).date()
    service = PerformanceService(session)
    try:
        return await service.metrics(
            portfolio,
            period=period,
            end=effective_end,
            custom_start=start_date,
        )
    except InvalidPeriodError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    except ValuationDataError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Insufficient pricing or transaction data to calculate performance: {exc}",
        )


@router.get("/portfolio/{portfolio_id}/compare", response_model=PortfolioComparison)
async def compare_portfolio_periods(
    portfolio_id: uuid.UUID,
    date_a: date = Query(..., description="Earlier cut-off date"),
    date_b: date = Query(..., description="Later cut-off date"),
    top_n: int = Query(default=5, ge=1, le=20, description="Number of top contributors/detractors"),
    principal: Principal = Depends(require_roles(*PERFORMANCE_READERS)),
    session: AsyncSession = Depends(get_session),
) -> PortfolioComparison:
    """Compare portfolio value, asset allocation shifts and performance contributors between two dates (RF-09)."""
    portfolio = await _scoped_portfolio(session, portfolio_id, principal)

    service = PerformanceService(session)
    try:
        return await service.compare(portfolio, date_a=date_a, date_b=date_b, top_n=top_n)
    except InvalidPeriodError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )
    except ValuationDataError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Insufficient pricing or transaction data for comparison: {exc}",
        )
