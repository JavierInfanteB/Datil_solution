"""Portal read endpoints (RF-08) with object-level scoping.

A CLIENT only sees their own portfolios and an ADVISOR only those of their own clients; every
other role is already limited by the role guard. Out-of-scope identifiers answer 404 so that
their existence is not revealed.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints._common import Limit, Offset, not_found, paginate
from app.core.auth import ALL_ROLES, STAFF_ROLES, Principal, RoleCode, require_roles
from app.db.session import get_session
from app.models import (
    Account,
    Client,
    ExchangeRate,
    Instrument,
    Portfolio,
    Transaction,
    ValuationSnapshot,
)
from app.schemas.common import Page
from app.schemas.portal import (
    ClientSummary,
    ExchangeRateRead,
    ScopedPortfolioRead,
    TransactionRead,
    ValuationHistoryPoint,
)
from app.schemas.portfolios import PortfolioRead
from app.services.risk_exposure import load_portfolio_context
from app.services.risk_service import client_in_scope

router = APIRouter(prefix="/portal", tags=["portal"])


def _scope(principal: Principal) -> list[ColumnElement[bool]]:
    if principal.role is RoleCode.CLIENT:
        return [Client.user_id == principal.user_id]
    if principal.role is RoleCode.ADVISOR:
        return [Client.advisor_id == principal.user_id]
    return []


async def _require_portfolio(session: AsyncSession, portfolio_id: uuid.UUID, principal: Principal) -> None:
    context = await load_portfolio_context(session, portfolio_id)
    if context is None or not client_in_scope(context[1], principal):
        raise not_found()


@router.get("/portfolios", response_model=Page[ScopedPortfolioRead])
async def list_scoped_portfolios(
    limit: Limit = 100,
    offset: Offset = 0,
    principal: Principal = Depends(require_roles(*ALL_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> Page[ScopedPortfolioRead]:
    stmt = (
        select(Portfolio, Client)
        .join(Account, Account.id == Portfolio.account_id)
        .join(Client, Client.id == Account.client_id)
        .where(*_scope(principal))
    )
    total = (await session.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))).scalar_one()
    rows = (await session.execute(stmt.order_by(Portfolio.portfolio_code).limit(limit).offset(offset))).all()
    items = [
        ScopedPortfolioRead(
            **{name: getattr(p, name) for name in PortfolioRead.model_fields},
            client_id=c.id,
            client_code=c.client_code,
            client_name=f"{c.first_name} {c.last_name}",
        )
        for p, c in rows
    ]
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/clients", response_model=Page[ClientSummary])
async def list_scoped_clients(
    limit: Limit = 100,
    offset: Offset = 0,
    principal: Principal = Depends(require_roles(*STAFF_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> Page[ClientSummary]:
    stmt = select(Client).where(*_scope(principal)).order_by(Client.client_code)
    rows, total = await paginate(session, stmt, limit, offset)
    return Page(items=[ClientSummary.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get("/portfolios/{portfolio_id}/transactions", response_model=Page[TransactionRead])
async def list_portfolio_transactions(
    portfolio_id: uuid.UUID,
    limit: Limit = 50,
    offset: Offset = 0,
    principal: Principal = Depends(require_roles(*ALL_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> Page[TransactionRead]:
    await _require_portfolio(session, portfolio_id, principal)
    stmt = (
        select(Transaction, Instrument.ticker)
        .outerjoin(Instrument, Instrument.id == Transaction.instrument_id)
        .where(Transaction.portfolio_id == portfolio_id)
    )
    total = (await session.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))).scalar_one()
    rows = (
        await session.execute(stmt.order_by(Transaction.trade_date.desc(), Transaction.id).limit(limit).offset(offset))
    ).all()
    items = [
        TransactionRead(
            **{name: getattr(t, name) for name in TransactionRead.model_fields if name != "ticker"},
            ticker=ticker,
        )
        for t, ticker in rows
    ]
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/portfolios/{portfolio_id}/valuation-history", response_model=list[ValuationHistoryPoint])
async def valuation_history(
    portfolio_id: uuid.UUID,
    points: Annotated[int, Query(ge=1, le=500)] = 120,
    principal: Principal = Depends(require_roles(*ALL_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> list[ValuationHistoryPoint]:
    """Latest valuation snapshots, oldest first (one point per cut-off date)."""
    await _require_portfolio(session, portfolio_id, principal)
    rows = (
        (
            await session.execute(
                select(ValuationSnapshot)
                .where(ValuationSnapshot.portfolio_id == portfolio_id)
                .order_by(ValuationSnapshot.cut_off_date.desc(), ValuationSnapshot.calculated_at.desc())
                .limit(points * 2)
            )
        )
        .scalars()
        .all()
    )
    seen: dict[object, ValuationSnapshot] = {}
    for snap in rows:
        seen.setdefault(snap.cut_off_date, snap)
    ordered = sorted(seen.values(), key=lambda s: s.cut_off_date)[-points:]
    return [ValuationHistoryPoint.model_validate(s) for s in ordered]


@router.get("/exchange-rates", response_model=Page[ExchangeRateRead])
async def list_exchange_rates(
    limit: Limit = 50,
    offset: Offset = 0,
    _: Principal = Depends(require_roles(*STAFF_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> Page[ExchangeRateRead]:
    stmt = select(ExchangeRate).order_by(ExchangeRate.rate_date.desc(), ExchangeRate.base_currency, ExchangeRate.quote_currency)
    rows, total = await paginate(session, stmt, limit, offset)
    return Page(items=[ExchangeRateRead.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)
