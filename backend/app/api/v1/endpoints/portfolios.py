import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import Limit, Offset, commit, not_found, paginate
from app.core.auth import CLIENT_DATA_WRITERS, STAFF_ROLES, RoleCode, require_roles
from app.db.session import get_session
from app.models import Portfolio
from app.models.enums import PortfolioStatus, PortfolioStrategy
from app.schemas.common import Page
from app.schemas.portfolios import PortfolioCreate, PortfolioRead, PortfolioUpdate

router = APIRouter(prefix="/portfolios", tags=["portfolios"])

PORTFOLIO_WRITERS = (*CLIENT_DATA_WRITERS, RoleCode.PORTFOLIO_MANAGER)


@router.get("", response_model=Page[PortfolioRead], dependencies=[Depends(require_roles(*STAFF_ROLES))])
async def list_portfolios(
    account_id: uuid.UUID | None = None,
    strategy: PortfolioStrategy | None = None,
    portfolio_status: PortfolioStatus | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
    session: AsyncSession = Depends(get_session),
) -> Page[PortfolioRead]:
    stmt = select(Portfolio).order_by(Portfolio.portfolio_code)
    if account_id:
        stmt = stmt.where(Portfolio.account_id == account_id)
    if strategy:
        stmt = stmt.where(Portfolio.strategy == strategy)
    if portfolio_status:
        stmt = stmt.where(Portfolio.status == portfolio_status)
    rows, total = await paginate(session, stmt, limit, offset)
    return Page(items=[PortfolioRead.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get("/{portfolio_id}", response_model=PortfolioRead, dependencies=[Depends(require_roles(*STAFF_ROLES))])
async def get_portfolio(portfolio_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> Portfolio:
    portfolio = await session.get(Portfolio, portfolio_id)
    if portfolio is None:
        raise not_found()
    return portfolio


@router.post(
    "",
    response_model=PortfolioRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*PORTFOLIO_WRITERS))],
)
async def create_portfolio(payload: PortfolioCreate, session: AsyncSession = Depends(get_session)) -> Portfolio:
    portfolio = Portfolio(**payload.model_dump())
    session.add(portfolio)
    await commit(session)
    await session.refresh(portfolio)
    return portfolio


@router.patch("/{portfolio_id}", response_model=PortfolioRead, dependencies=[Depends(require_roles(*PORTFOLIO_WRITERS))])
async def update_portfolio(
    portfolio_id: uuid.UUID, payload: PortfolioUpdate, session: AsyncSession = Depends(get_session)
) -> Portfolio:
    portfolio = await session.get(Portfolio, portfolio_id)
    if portfolio is None:
        raise not_found()
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(portfolio, field, value)
    await commit(session)
    await session.refresh(portfolio)
    return portfolio


@router.delete(
    "/{portfolio_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_roles(*PORTFOLIO_WRITERS))],
)
async def close_portfolio(portfolio_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> Response:
    """Soft delete: the portfolio is marked CLOSED."""
    portfolio = await session.get(Portfolio, portfolio_id)
    if portfolio is None:
        raise not_found()
    portfolio.status = PortfolioStatus.CLOSED
    await commit(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
