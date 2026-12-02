"""Pure financial mathematics for valuation and performance (RF-03, RF-04). No I/O, no ORM.

Conventions
* FX table: ``(base, quote) -> rate`` meaning 1 base = rate quote.
* Accrued interest: bonds with a coupon rate and maturity date are assumed to have a face value of
  100 per unit and semi-annual coupons counted back from maturity (Act/365 accrual). Instruments
  without a coupon rate or maturity accrue nothing.
* Realized P&L of a sale = net proceeds (after commission and tax) - quantity * average cost.
"""

import calendar
import math
import uuid
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal

from app.models.enums import TransactionType

METHODOLOGY_VERSION = "v1.0.0-MTM-TWR-XIRR"  # stamped on every snapshot (max 20 chars)

ASSUMED_FACE_VALUE = Decimal(100)
COUPON_PERIOD_MONTHS = 6
DAYS_IN_YEAR = Decimal(365)

Q4 = Decimal("0.0001")
Q6 = Decimal("0.000001")

FxTable = Mapping[tuple[str, str], Decimal]


class ValuationDataError(Exception):
    """Market data or transaction history is insufficient or inconsistent for the calculation."""


def quantize(value: Decimal, exp: Decimal) -> Decimal:
    return value.quantize(exp, rounding=ROUND_HALF_EVEN)


# ----------------------------------------------------------------------------------- FX


def _one_hop(table: FxTable, source: str, target: str) -> Decimal | None:
    direct = table.get((source, target))
    if direct:
        return direct
    inverse = table.get((target, source))
    if inverse:
        return Decimal(1) / inverse
    return None


def fx_rate(table: FxTable, source: str, target: str) -> Decimal:
    """Rate converting one unit of `source` into `target` (direct, inverse or via a pivot)."""
    if source == target:
        return Decimal(1)
    rate = _one_hop(table, source, target)
    if rate is not None:
        return rate
    currencies = {c for pair in table for c in pair} - {source, target}
    for pivot in sorted(currencies):
        first, second = _one_hop(table, source, pivot), _one_hop(table, pivot, target)
        if first is not None and second is not None:
            return first * second
    raise ValuationDataError(f"No FX rate available for {source}->{target}")


# ------------------------------------------------------------------------ accrued interest


def add_months(day: date, months: int) -> date:
    index = day.year * 12 + (day.month - 1) + months
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def accrued_interest_per_unit(coupon_rate: Decimal | None, maturity: date | None, as_of: date) -> Decimal:
    """Accrued coupon per unit, in the instrument currency (see module docstring)."""
    if not coupon_rate or maturity is None or as_of >= maturity:
        return Decimal(0)
    last_coupon = maturity
    for step in range(1, 801):
        last_coupon = add_months(maturity, -COUPON_PERIOD_MONTHS * step)
        if last_coupon <= as_of:
            break
    days = (as_of - last_coupon).days
    return ASSUMED_FACE_VALUE * coupon_rate / 100 * Decimal(days) / DAYS_IN_YEAR


# ------------------------------------------------------------------- transaction replay


@dataclass(frozen=True)
class TradeRecord:
    """Settled transaction reduced to what valuation needs. `on` is the UTC trade date."""

    on: date
    order: int  # stable tiebreaker within the same day
    kind: TransactionType
    instrument_id: uuid.UUID | None
    quantity: Decimal
    price: Decimal
    net_amount: Decimal  # signed cash impact (inflow +)
    currency: str


@dataclass
class Holding:
    quantity: Decimal
    average_cost: Decimal
    currency: str


@dataclass(frozen=True)
class OpeningHolding:
    """Live position without any transaction history; counted from `effective_from` onwards."""

    instrument_id: uuid.UUID
    quantity: Decimal
    average_cost: Decimal
    currency: str
    effective_from: date


@dataclass(frozen=True)
class RealizedGain:
    on: date
    instrument_id: uuid.UUID
    amount: Decimal
    currency: str


TRADE_KINDS = (TransactionType.BUY, TransactionType.SELL)
EXTERNAL_FLOW_KINDS = (TransactionType.DEPOSIT, TransactionType.WITHDRAWAL)
INCOME_KINDS = (TransactionType.DIVIDEND, TransactionType.COUPON)
COST_KINDS = (TransactionType.FEE, TransactionType.TAX)


def replay_holdings(
    trades: Iterable[TradeRecord], as_of: date, opening: Iterable[OpeningHolding] = ()
) -> tuple[dict[uuid.UUID, Holding], list[RealizedGain]]:
    """Holdings (quantity > 0) and realized gains implied by the history up to `as_of`."""
    ordered = sorted(trades, key=lambda t: (t.on, t.order))
    traded = {t.instrument_id for t in ordered if t.kind in TRADE_KINDS and t.instrument_id}
    holdings: dict[uuid.UUID, Holding] = {}
    for item in opening:
        if item.instrument_id not in traded and item.effective_from <= as_of and item.quantity > 0:
            holdings[item.instrument_id] = Holding(item.quantity, item.average_cost, item.currency)

    realized: list[RealizedGain] = []
    for trade in ordered:
        if trade.on > as_of:
            break
        if trade.kind not in TRADE_KINDS or trade.instrument_id is None:
            continue
        holding = holdings.setdefault(trade.instrument_id, Holding(Decimal(0), Decimal(0), trade.currency))
        if trade.kind is TransactionType.BUY:
            new_quantity = holding.quantity + trade.quantity
            if new_quantity > 0:
                holding.average_cost = quantize(
                    (holding.quantity * holding.average_cost + trade.quantity * trade.price) / new_quantity, Q6
                )
            holding.quantity = new_quantity
            holding.currency = trade.currency
        else:
            if trade.quantity > holding.quantity:
                raise ValuationDataError("Transaction history sells more than was bought; run reconciliation")
            realized.append(
                RealizedGain(
                    trade.on,
                    trade.instrument_id,
                    trade.net_amount - trade.quantity * holding.average_cost,
                    trade.currency,
                )
            )
            holding.quantity -= trade.quantity
            if holding.quantity == 0:
                holding.average_cost = Decimal(0)
    return {k: v for k, v in holdings.items() if v.quantity > 0}, realized


def cash_balances(trades: Iterable[TradeRecord], as_of: date) -> dict[str, Decimal]:
    """Cash per currency: sum of the signed net amounts of every settled transaction."""
    balances: dict[str, Decimal] = defaultdict(Decimal)
    for trade in trades:
        if trade.on <= as_of:
            balances[trade.currency] += trade.net_amount
    return dict(balances)


# ------------------------------------------------------------------------- market data

MAX_STALENESS_DAYS = 7  # newest usable price / FX quote may be at most this many days old


@dataclass(frozen=True)
class PricePoint:
    on: date
    value: Decimal
    currency: str


class MarketData:
    """In-memory price and FX history with "latest on or before the date" lookups.

    Entries sharing a date must be ordered by ascending priority: the last one wins.
    """

    def __init__(
        self,
        prices: Mapping[uuid.UUID, Sequence[PricePoint]],
        fx: Mapping[tuple[str, str], Sequence[tuple[date, Decimal]]],
        max_staleness_days: int = MAX_STALENESS_DAYS,
    ) -> None:
        self._prices = {k: sorted(v, key=lambda p: p.on) for k, v in prices.items()}
        self._price_days = {k: [p.on for p in v] for k, v in self._prices.items()}
        self._fx = {k: sorted(v, key=lambda r: r[0]) for k, v in fx.items()}
        self._fx_days = {k: [d for d, _ in v] for k, v in self._fx.items()}
        self._max_staleness = max_staleness_days
        self._fx_cache: dict[date, dict[tuple[str, str], Decimal]] = {}

    def price(self, instrument_id: uuid.UUID, as_of: date) -> PricePoint:
        points, days = self._prices.get(instrument_id, []), self._price_days.get(instrument_id, [])
        index = bisect_right(days, as_of) - 1
        if index < 0 or (as_of - points[index].on).days > self._max_staleness:
            raise ValuationDataError(f"No market price for instrument {instrument_id} on or before {as_of}")
        return points[index]

    def fx_table(self, as_of: date) -> dict[tuple[str, str], Decimal]:
        cached = self._fx_cache.get(as_of)
        if cached is not None:
            return cached
        table: dict[tuple[str, str], Decimal] = {}
        for pair, rows in self._fx.items():
            index = bisect_right(self._fx_days[pair], as_of) - 1
            if index >= 0 and (as_of - rows[index][0]).days <= self._max_staleness:
                table[pair] = rows[index][1]
        self._fx_cache[as_of] = table
        return table

    def fx(self, source: str, target: str, as_of: date) -> Decimal:
        return fx_rate(self.fx_table(as_of), source, target)


# --------------------------------------------------------------------------- returns


@dataclass(frozen=True)
class SubPeriod:
    start: date
    end: date
    begin_value: Decimal
    end_value: Decimal  # value just before the closing cash flow
    net_cash_flow: Decimal  # the closing flow (0 for the last sub-period)
    return_fraction: Decimal | None  # None when begin_value <= 0


def _sub_period(
    start: date, end: date, begin: Decimal, end_value: Decimal, flow: Decimal
) -> SubPeriod:
    ret = (end_value - begin) / begin if begin > 0 else None
    return SubPeriod(start, end, begin, end_value, flow, ret)


def twr_sub_periods(
    start: date,
    end: date,
    start_value: Decimal,
    flows: Iterable[tuple[date, Decimal]],
    value_at: Callable[[date], Decimal],
) -> tuple[Decimal | None, list[SubPeriod]]:
    """Time-weighted return over (start, end] as a fraction (0.05 = 5%).

    External flows are assumed to happen at the end of their day, so `value_at(d)` (end-of-day
    value, flow included) minus the flow is the value just before it. The period is cut at every
    flow date and the sub-period returns are compounded geometrically:

        R_k = (V(t_k) - C_k) / V(t_{k-1}) - 1,    TWR = prod(1 + R_k) - 1

    Sub-periods starting from a non-positive value carry no return and are skipped.
    """
    by_day: dict[date, Decimal] = defaultdict(Decimal)
    for day, amount in flows:
        if start < day <= end:
            by_day[day] += amount

    subs: list[SubPeriod] = []
    begin_day, begin_value = start, start_value
    for day in sorted(by_day):
        flow = by_day[day]
        value = value_at(day)
        subs.append(_sub_period(begin_day, day, begin_value, value - flow, flow))
        begin_day, begin_value = day, value
    if begin_day < end:
        subs.append(_sub_period(begin_day, end, begin_value, value_at(end), Decimal(0)))

    returns = [s.return_fraction for s in subs if s.return_fraction is not None]
    if not returns:
        return None, subs
    growth = Decimal(1)
    for ret in returns:
        growth *= 1 + ret
    return growth - 1, subs


def annualize(return_fraction: Decimal, days: int) -> Decimal | None:
    """Compound a return over `days` into a 365-day rate; only meaningful for >= 1 year."""
    if days < 365:
        return None
    growth = 1 + return_fraction
    if growth <= 0:
        return Decimal(-1)
    return growth ** (DAYS_IN_YEAR / Decimal(days)) - 1


XIRR_MIN_RATE = -0.999999
XIRR_MAX_RATE = 10_000.0  # 1,000,000 % per year: beyond this the result is not meaningful
XIRR_MAX_ITERATIONS = 200
XIRR_TOLERANCE = 1e-10


def xirr(flows: Sequence[tuple[date, Decimal]]) -> Decimal | None:
    """Annualized money-weighted return (Act/365) from dated investor cash flows.

    Sign convention: money put in is negative (opening value, deposits), money taken out is
    positive (withdrawals, terminal value). Solves  sum(cf_k * (1 + r)^(-(t_k - t_0)/365)) = 0,
    the same equation as `V(T1) = sum C_k * (1 + r)^((T1 - t_k)/365)` of the methodology.

    Newton-Raphson steps are used while they stay inside a bracketing interval that is shrunk on
    every iteration; otherwise bisection is used, so the iteration always terminates. Returns
    None when there is no sign change (no solution) or the rate is outside safety limits.
    """
    cleaned = [(d, float(a)) for d, a in flows if a != 0]
    if len(cleaned) < 2 or not any(a < 0 for _, a in cleaned) or not any(a > 0 for _, a in cleaned):
        return None
    origin = min(d for d, _ in cleaned)
    years = [((d - origin).days / 365.0, a) for d, a in cleaned]

    def npv(rate: float) -> float:
        return sum(a * (1.0 + rate) ** (-t) for t, a in years)

    def slope(rate: float) -> float:
        return sum(-t * a * (1.0 + rate) ** (-t - 1.0) for t, a in years)

    try:
        low, high = XIRR_MIN_RATE, 1.0
        f_low, f_high = npv(low), npv(high)
        while f_low * f_high > 0 and high < XIRR_MAX_RATE:
            high *= 2
            f_high = npv(high)
        if f_low * f_high > 0:
            return None
        rate = 0.1
        for _ in range(XIRR_MAX_ITERATIONS):
            value = npv(rate)
            if abs(value) < XIRR_TOLERANCE:
                break
            if (value > 0) == (f_low > 0):
                low, f_low = rate, value
            else:
                high, f_high = rate, value
            derivative = slope(rate)
            step_to = rate - value / derivative if derivative else math.nan
            rate = step_to if low < step_to < high else (low + high) / 2.0
            if high - low < XIRR_TOLERANCE:
                break
    except (OverflowError, ZeroDivisionError):
        return None
    if not math.isfinite(rate) or not XIRR_MIN_RATE < rate < XIRR_MAX_RATE:
        return None
    return Decimal(repr(rate))
