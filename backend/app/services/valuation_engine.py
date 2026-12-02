"""Data loading and mark-to-market valuation shared by ValuationService and PerformanceService.

A `Ledger` is an in-memory, read-only view of one portfolio up to an end date: settled
transactions, live positions that have no transaction history ("opening holdings"), instruments
and market data. Everything computed from it is deterministic, which is what makes a valuation
reproducible (RF-03).

Opening holdings (positions without settled BUY/SELL history, e.g. migrated balances) enter the
portfolio on the date their position row was last updated and are treated as an in-kind
contribution at that day's market value, so they never distort time-weighted returns.
"""

import uuid
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ExchangeRate, Instrument, MarketPrice, Portfolio, Position, Transaction
from app.models.enums import PriceSource, TransactionStatus, TransactionType
from app.services.finance_math import (
    COST_KINDS,
    EXTERNAL_FLOW_KINDS,
    INCOME_KINDS,
    Q4,
    Q6,
    MarketData,
    OpeningHolding,
    PricePoint,
    TradeRecord,
    ValuationDataError,
    accrued_interest_per_unit,
    cash_balances,
    quantize,
    replay_holdings,
)

# When several sources quote the same day, the highest rank wins (MANUAL is the weakest).
SOURCE_RANK = {
    PriceSource.MANUAL: 0,
    PriceSource.BIVA: 1,
    PriceSource.BMV: 2,
    PriceSource.BLOOMBERG: 3,
    PriceSource.VALMER: 4,
}


@dataclass(frozen=True)
class PositionValue:
    instrument_id: uuid.UUID
    quantity: Decimal
    market_price: Decimal
    price_date: date
    price_currency: str
    fx_rate: Decimal
    accrued_interest: Decimal
    market_value: Decimal  # base currency: quantity * price * fx + accrued interest
    cost_basis: Decimal  # base currency, translated at the cut-off FX rate
    unrealized_pnl: Decimal
    weight_pct: Decimal


@dataclass(frozen=True)
class PortfolioValue:
    as_of: date
    positions: list[PositionValue]
    cash_by_currency: dict[str, Decimal]
    cash_balance: Decimal  # base currency
    fx_rates: dict[str, Decimal]  # "USD->MXN" -> rate actually used
    total_asset_value: Decimal
    total_cost_basis: Decimal
    unrealized_pnl: Decimal
    total_value: Decimal


@dataclass
class Ledger:
    portfolio_id: uuid.UUID
    base_currency: str
    benchmark_instrument_id: uuid.UUID | None
    benchmark_ticker: str | None
    trades: list[TradeRecord]
    opening: list[OpeningHolding]
    instruments: dict[uuid.UUID, Instrument]
    market: MarketData
    _values: dict[date, PortfolioValue] = field(default_factory=dict, repr=False)

    @property
    def inception(self) -> date | None:
        days = [t.on for t in self.trades] + [o.effective_from for o in self.opening]
        return min(days) if days else None


# ------------------------------------------------------------------------------- loading


def _utc_date(moment: datetime) -> date:
    return moment.astimezone(UTC).date()


async def load_ledger(session: AsyncSession, portfolio: Portfolio, end: date) -> Ledger:
    """Load everything needed to value `portfolio` on any date up to `end` (inclusive)."""
    limit = datetime.combine(end + timedelta(days=1), time.min, tzinfo=UTC)
    transactions = (
        await session.scalars(
            select(Transaction)
            .where(
                Transaction.portfolio_id == portfolio.id,
                Transaction.status == TransactionStatus.SETTLED,
                Transaction.trade_date < limit,
            )
            .order_by(Transaction.trade_date, Transaction.created_at, Transaction.id)
        )
    ).all()
    trades = [
        TradeRecord(
            on=_utc_date(t.trade_date),
            order=index,
            kind=t.transaction_type,
            instrument_id=t.instrument_id,
            quantity=t.quantity,
            price=t.price,
            net_amount=t.net_amount,
            currency=t.currency,
        )
        for index, t in enumerate(transactions)
    ]

    trade_kinds = (TransactionType.BUY, TransactionType.SELL)
    traded = {t.instrument_id for t in trades if t.instrument_id and t.kind in trade_kinds}
    positions = (await session.scalars(select(Position).where(Position.portfolio_id == portfolio.id))).all()
    opening = [
        OpeningHolding(
            p.instrument_id, p.quantity, p.average_cost_price, p.cost_currency, _utc_date(p.last_updated_at)
        )
        for p in positions
        if p.instrument_id not in traded and p.quantity > 0
    ]

    benchmark: Instrument | None = None
    if portfolio.benchmark_id:
        benchmark = await session.scalar(select(Instrument).where(Instrument.ticker == portfolio.benchmark_id))

    instrument_ids = {t.instrument_id for t in trades if t.instrument_id} | {o.instrument_id for o in opening}
    if benchmark is not None:
        instrument_ids.add(benchmark.id)

    instruments: dict[uuid.UUID, Instrument] = {}
    prices: dict[uuid.UUID, list[PricePoint]] = {}
    if instrument_ids:
        instruments = {
            i.id: i for i in await session.scalars(select(Instrument).where(Instrument.id.in_(instrument_ids)))
        }
        price_rows = (
            await session.execute(
                select(
                    MarketPrice.instrument_id,
                    MarketPrice.price_date,
                    MarketPrice.close_price,
                    MarketPrice.currency,
                    MarketPrice.source,
                ).where(MarketPrice.instrument_id.in_(instrument_ids), MarketPrice.price_date <= end)
            )
        ).all()
        for iid, day, close, currency, source in sorted(price_rows, key=lambda r: (r[1], SOURCE_RANK[r[4]])):
            prices.setdefault(iid, []).append(PricePoint(day, close, currency))

    fx_rows = (
        await session.execute(
            select(
                ExchangeRate.base_currency,
                ExchangeRate.quote_currency,
                ExchangeRate.rate_date,
                ExchangeRate.rate,
                ExchangeRate.source,
            ).where(ExchangeRate.rate_date <= end)
        )
    ).all()
    fx: dict[tuple[str, str], list[tuple[date, Decimal]]] = {}
    for base, quote, day, rate, source in sorted(fx_rows, key=lambda r: (r[2], SOURCE_RANK[r[4]])):
        fx.setdefault((base, quote), []).append((day, rate))

    return Ledger(
        portfolio_id=portfolio.id,
        base_currency=portfolio.base_currency,
        benchmark_instrument_id=benchmark.id if benchmark else None,
        benchmark_ticker=portfolio.benchmark_id,
        trades=trades,
        opening=opening,
        instruments=instruments,
        market=MarketData(prices, fx),
    )


# -------------------------------------------------------------------------- valuation


def convert(ledger: Ledger, amount: Decimal, currency: str, day: date, fallback_day: date) -> Decimal:
    """Convert a historical amount to the base currency at `day`, else at `fallback_day`."""
    if currency == ledger.base_currency:
        return amount
    try:
        rate = ledger.market.fx(currency, ledger.base_currency, day)
    except ValuationDataError:
        rate = ledger.market.fx(currency, ledger.base_currency, fallback_day)
    return amount * rate


def _value_holding(
    ledger: Ledger,
    instrument_id: uuid.UUID,
    quantity: Decimal,
    average_cost: Decimal,
    cost_currency: str,
    as_of: date,
) -> PositionValue:
    """MarketValue = Quantity * Price * FX + AccruedInterest (Section 4.1)."""
    base = ledger.base_currency
    instrument = ledger.instruments[instrument_id]
    price = ledger.market.price(instrument_id, as_of)
    fx = ledger.market.fx(price.currency, base, as_of)
    accrued = quantize(
        quantity * accrued_interest_per_unit(instrument.coupon_rate, instrument.maturity_date, as_of) * fx, Q4
    )
    market_value = quantize(quantity * price.value * fx, Q4) + accrued
    cost_basis = quantize(quantity * average_cost * ledger.market.fx(cost_currency, base, as_of), Q4)
    return PositionValue(
        instrument_id=instrument_id,
        quantity=quantity,
        market_price=price.value,
        price_date=price.on,
        price_currency=price.currency,
        fx_rate=quantize(fx, Q6),
        accrued_interest=accrued,
        market_value=market_value,
        cost_basis=cost_basis,
        unrealized_pnl=market_value - cost_basis,
        weight_pct=Decimal(0),
    )


def value_portfolio(ledger: Ledger, as_of: date) -> PortfolioValue:
    """Mark the whole portfolio to market at `as_of` (cached per date)."""
    cached = ledger._values.get(as_of)
    if cached is not None:
        return cached

    base = ledger.base_currency
    holdings, _ = replay_holdings(ledger.trades, as_of, ledger.opening)
    ordered = sorted(holdings.items(), key=lambda kv: ledger.instruments[kv[0]].ticker)
    positions = [
        _value_holding(ledger, iid, h.quantity, h.average_cost, h.currency, as_of) for iid, h in ordered
    ]

    fx_rates: dict[str, Decimal] = {}
    for p in positions:
        if p.price_currency != base:
            fx_rates[f"{p.price_currency}->{base}"] = p.fx_rate

    cash_by_currency = {c: a for c, a in cash_balances(ledger.trades, as_of).items() if a != 0}
    cash = Decimal(0)
    for currency, amount in cash_by_currency.items():
        rate = ledger.market.fx(currency, base, as_of)
        if currency != base:
            fx_rates[f"{currency}->{base}"] = quantize(rate, Q6)
        cash += amount * rate
    cash = quantize(cash, Q4)

    assets = sum((p.market_value for p in positions), Decimal(0))
    total = assets + cash
    positions = [
        replace(p, weight_pct=quantize(p.market_value / total * 100, Q4) if total > 0 else Decimal(0))
        for p in positions
    ]
    cost = sum((p.cost_basis for p in positions), Decimal(0))
    value = PortfolioValue(
        as_of=as_of,
        positions=positions,
        cash_by_currency=cash_by_currency,
        cash_balance=cash,
        fx_rates=fx_rates,
        total_asset_value=assets,
        total_cost_basis=cost,
        unrealized_pnl=assets - cost,
        total_value=total,
    )
    ledger._values[as_of] = value
    return value


# ------------------------------------------------------------------- flows and P&L


def _in_window(day: date, start: date, end: date) -> bool:
    return start < day <= end


def _in_kind_value(ledger: Ledger, item: OpeningHolding, fallback_day: date) -> Decimal:
    """Value at which an opening holding enters the portfolio (market value, else cost)."""
    try:
        return _value_holding(
            ledger, item.instrument_id, item.quantity, item.average_cost, item.currency, item.effective_from
        ).market_value
    except ValuationDataError:
        return convert(ledger, item.quantity * item.average_cost, item.currency, item.effective_from, fallback_day)


def external_flows(ledger: Ledger, start: date, end: date) -> list[tuple[date, Decimal]]:
    """Net external flows into the portfolio (deposits +, withdrawals -) within (start, end]."""
    flows = [
        (t.on, convert(ledger, t.net_amount, t.currency, t.on, end))
        for t in ledger.trades
        if t.kind in EXTERNAL_FLOW_KINDS and _in_window(t.on, start, end)
    ]
    flows += [
        (o.effective_from, _in_kind_value(ledger, o, end))
        for o in ledger.opening
        if _in_window(o.effective_from, start, end)
    ]
    return flows


def realized_pnl(ledger: Ledger, start: date, end: date) -> Decimal:
    """Gains on sales within (start, end]: net proceeds minus quantity * average cost."""
    _, gains = replay_holdings(ledger.trades, end, ledger.opening)
    return sum(
        (convert(ledger, g.amount, g.currency, g.on, end) for g in gains if _in_window(g.on, start, end)),
        Decimal(0),
    )


def income_total(ledger: Ledger, start: date, end: date) -> Decimal:
    """Dividends and coupons received within (start, end]."""
    return sum(
        (
            convert(ledger, t.net_amount, t.currency, t.on, end)
            for t in ledger.trades
            if t.kind in INCOME_KINDS and _in_window(t.on, start, end)
        ),
        Decimal(0),
    )


def costs_total(ledger: Ledger, start: date, end: date) -> Decimal:
    """FEE and TAX transactions within (start, end] (negative: they reduce the portfolio)."""
    return sum(
        (
            convert(ledger, t.net_amount, t.currency, t.on, end)
            for t in ledger.trades
            if t.kind in COST_KINDS and _in_window(t.on, start, end)
        ),
        Decimal(0),
    )


def instrument_cash_flows(ledger: Ledger, start: date, end: date) -> dict[uuid.UUID, Decimal]:
    """Cash generated per instrument within (start, end]: buys -, sells/dividends/coupons +.

    Opening holdings that enter in the window count as a purchase at their entry value.
    """
    flows: dict[uuid.UUID, Decimal] = {}
    for t in ledger.trades:
        if t.instrument_id is not None and _in_window(t.on, start, end):
            flows[t.instrument_id] = flows.get(t.instrument_id, Decimal(0)) + convert(
                ledger, t.net_amount, t.currency, t.on, end
            )
    for o in ledger.opening:
        if _in_window(o.effective_from, start, end):
            flows[o.instrument_id] = flows.get(o.instrument_id, Decimal(0)) - _in_kind_value(ledger, o, end)
    return flows


def benchmark_return(ledger: Ledger, start: date, end: date) -> Decimal | None:
    """Price return of the portfolio benchmark between two dates, if it can be priced."""
    if ledger.benchmark_instrument_id is None:
        return None
    try:
        first = ledger.market.price(ledger.benchmark_instrument_id, start).value
        last = ledger.market.price(ledger.benchmark_instrument_id, end).value
    except ValuationDataError:
        return None
    return last / first - 1 if first > 0 else None
