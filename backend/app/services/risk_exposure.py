"""Portfolio exposure maths shared by suitability checks and risk monitoring (RF-06, RF-07).

Exposures are computed from an immutable valuation snapshot, so every figure can be traced to a
reproducible valuation run. Percentages are relative to total portfolio value (cash included),
which matches `valuation_positions.weight_pct`.

Scope decisions (Section 4.4):
- Issuer limit: only private issuers. Government debt and issuer-less instruments (cash) are
  exempt, and so are funds/ETFs, whose "issuer" is the management company, not the credit risk.
- Sector limit: the GOVERNMENT and DIVERSIFIED pseudo-sectors are exempt.
- Currency limit: positions priced in a currency other than the portfolio base currency. Foreign
  cash is not part of a snapshot's positions and is therefore not included.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Account,
    Client,
    Instrument,
    Portfolio,
    PortfolioLimit,
    ValuationPosition,
    ValuationSnapshot,
)
from app.models.enums import AssetClass, ClientSegment, LiquidityTier
from app.services.finance_math import Q4, quantize
from app.services.risk_service import ProfileLimits

HUNDRED = Decimal(100)

PRIVATE_ISSUER_ASSET_CLASSES = frozenset(
    {AssetClass.EQUITY, AssetClass.FIXED_INCOME_CORP, AssetClass.DERIVATIVE}
)
EQUITY_ASSET_CLASSES = frozenset({AssetClass.EQUITY, AssetClass.ETF})
SECTOR_EXEMPT = frozenset({"GOVERNMENT", "DIVERSIFIED"})


@dataclass(frozen=True)
class EffectiveLimits:
    """Limits in force for a portfolio, as percentages (drawdown is a negative percentage)."""

    issuer_pct: Decimal = Decimal(15)
    sector_pct: Decimal = Decimal(35)
    foreign_currency_pct: Decimal = Decimal(25)
    equity_pct: Decimal = Decimal(100)
    derivative_pct: Decimal = Decimal(100)
    illiquid_pct: Decimal = Decimal(100)
    drawdown_pct: Decimal = Decimal(-10)


@dataclass(frozen=True)
class Holding:
    instrument_id: uuid.UUID
    ticker: str
    asset_class: AssetClass
    currency: str
    issuer: str | None
    sector: str | None
    liquidity_tier: LiquidityTier
    maturity_date: date | None
    market_value: Decimal  # portfolio base currency


@dataclass(frozen=True)
class Exposures:
    issuer: dict[str, Decimal]
    sector: dict[str, Decimal]
    foreign_currency: Decimal
    equity: Decimal
    derivative: Decimal
    illiquid: Decimal


def is_private_issuer(asset_class: AssetClass, issuer: str | None) -> bool:
    return issuer is not None and asset_class in PRIVATE_ISSUER_ASSET_CLASSES


def pct(value: Decimal, total: Decimal) -> Decimal:
    return quantize(value / total * HUNDRED, Q4) if total > 0 else Decimal(0)


def compute_exposures(holdings: list[Holding], total_value: Decimal, base_currency: str) -> Exposures:
    issuer: dict[str, Decimal] = defaultdict(Decimal)
    sector: dict[str, Decimal] = defaultdict(Decimal)
    foreign = equity = derivative = illiquid = Decimal(0)

    for h in holdings:
        if is_private_issuer(h.asset_class, h.issuer):
            issuer[h.issuer] += h.market_value  # type: ignore[index]
        if h.sector is not None and h.sector not in SECTOR_EXEMPT:
            sector[h.sector] += h.market_value
        if h.currency != base_currency:
            foreign += h.market_value
        if h.asset_class in EQUITY_ASSET_CLASSES:
            equity += h.market_value
        if h.asset_class is AssetClass.DERIVATIVE:
            derivative += h.market_value
        if h.liquidity_tier is LiquidityTier.LOW:
            illiquid += h.market_value

    return Exposures(
        issuer={k: pct(v, total_value) for k, v in issuer.items()},
        sector={k: pct(v, total_value) for k, v in sector.items()},
        foreign_currency=pct(foreign, total_value),
        equity=pct(equity, total_value),
        derivative=pct(derivative, total_value),
        illiquid=pct(illiquid, total_value),
    )


# ------------------------------------------------------------------------------ loading


async def load_portfolio_context(
    session: AsyncSession, portfolio_id: uuid.UUID
) -> tuple[Portfolio, Client] | None:
    row = (
        await session.execute(
            select(Portfolio, Client)
            .join(Account, Account.id == Portfolio.account_id)
            .join(Client, Client.id == Account.client_id)
            .where(Portfolio.id == portfolio_id)
        )
    ).first()
    return None if row is None else (row[0], row[1])


async def latest_snapshot(
    session: AsyncSession, portfolio_id: uuid.UUID, as_of: date | None = None
) -> ValuationSnapshot | None:
    stmt = select(ValuationSnapshot).where(ValuationSnapshot.portfolio_id == portfolio_id)
    if as_of is not None:
        stmt = stmt.where(ValuationSnapshot.cut_off_date <= as_of)
    return await session.scalar(
        stmt.order_by(ValuationSnapshot.cut_off_date.desc(), ValuationSnapshot.calculated_at.desc()).limit(1)
    )


async def load_holdings(session: AsyncSession, snapshot_id: uuid.UUID) -> list[Holding]:
    rows = (
        await session.execute(
            select(ValuationPosition, Instrument)
            .join(Instrument, Instrument.id == ValuationPosition.instrument_id)
            .where(ValuationPosition.snapshot_id == snapshot_id)
            .order_by(Instrument.ticker)
        )
    ).all()
    return [
        Holding(
            instrument_id=i.id,
            ticker=i.ticker,
            asset_class=i.asset_class,
            currency=i.currency,
            issuer=i.issuer,
            sector=i.sector,
            liquidity_tier=i.liquidity_tier,
            maturity_date=i.maturity_date,
            market_value=vp.market_value,
        )
        for vp, i in rows
    ]


async def resolve_limits(
    session: AsyncSession,
    portfolio_id: uuid.UUID,
    segment: ClientSegment,
    profile: ProfileLimits | None,
) -> EffectiveLimits:
    """Portfolio-specific `portfolio_limits` row, else the client-segment row, else the defaults.

    The client's profile matrix (Section 4.3) can only tighten the equity and illiquid limits and
    supplies the derivative limit.
    """
    row = await session.scalar(
        select(PortfolioLimit)
        .where(PortfolioLimit.portfolio_id == portfolio_id)
        .order_by(PortfolioLimit.created_at.desc())
        .limit(1)
    )
    if row is None:
        row = await session.scalar(
            select(PortfolioLimit)
            .where(PortfolioLimit.portfolio_id.is_(None), PortfolioLimit.segment == segment)
            .order_by(PortfolioLimit.created_at.desc())
            .limit(1)
        )

    base = EffectiveLimits()
    issuer, fx = base.issuer_pct, base.foreign_currency_pct
    equity, illiquid, drawdown = base.equity_pct, base.illiquid_pct, base.drawdown_pct
    if row is not None:
        issuer, fx = row.max_issuer_pct, row.max_foreign_currency_pct
        equity, illiquid, drawdown = row.max_equity_pct, row.max_illiquid_pct, row.max_drawdown_pct

    derivative = base.derivative_pct
    if profile is not None:
        equity = min(equity, profile.max_equity_pct)
        illiquid = min(illiquid, profile.max_illiquid_pct)
        derivative = profile.max_derivative_pct

    return EffectiveLimits(
        issuer_pct=issuer,
        sector_pct=base.sector_pct,
        foreign_currency_pct=fx,
        equity_pct=equity,
        derivative_pct=derivative,
        illiquid_pct=illiquid,
        drawdown_pct=drawdown,
    )
