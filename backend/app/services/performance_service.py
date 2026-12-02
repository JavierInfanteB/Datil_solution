"""Performance analytics (RF-04, RF-09): absolute P&L, TWR, MWR/XIRR, benchmark and comparisons.

Percentages in the results are in percent units (12.5 = 12.5%). A period (start, end] is measured
from the end-of-day value at `start` to the end-of-day value at `end`.
"""

import logging
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Portfolio
from app.schemas.performance import (
    AllocationShift,
    Contributor,
    PerformanceMetrics,
    PerformancePeriod,
    PortfolioComparison,
    SubPeriodReturn,
)
from app.services.finance_math import (
    METHODOLOGY_VERSION,
    Q4,
    ValuationDataError,
    annualize,
    quantize,
    twr_sub_periods,
    xirr,
)
from app.services.valuation_engine import (
    Ledger,
    benchmark_return,
    costs_total,
    external_flows,
    income_total,
    instrument_cash_flows,
    load_ledger,
    realized_pnl,
    value_portfolio,
)

logger = logging.getLogger(__name__)

CASH_BUCKET = "CASH"
RETURN_PCT_LIMIT = Decimal("9999.9999")  # NUMERIC(8, 4) column limit


class InvalidPeriodError(ValueError):
    """The requested period or date range is not valid."""


def to_pct(fraction: Decimal | None) -> Decimal | None:
    return None if fraction is None else quantize(fraction * 100, Q4)


def to_storable_pct(fraction: Decimal | None) -> Decimal | None:
    """Percent value for a NUMERIC(8, 4) column, or None when it would not fit."""
    pct = to_pct(fraction)
    return pct if pct is not None and abs(pct) <= RETURN_PCT_LIMIT else None


def resolve_start(period: PerformancePeriod, end: date, inception: date | None, custom_start: date | None) -> date:
    """Start (exclusive) of a standard period; the portfolio is valued at this date's close."""
    if period is PerformancePeriod.MTD:
        return end.replace(day=1) - timedelta(days=1)
    if period is PerformancePeriod.YTD:
        return date(end.year - 1, 12, 31)
    if period is PerformancePeriod.ONE_YEAR:
        return end - timedelta(days=365)
    if period is PerformancePeriod.INCEPTION:
        return inception - timedelta(days=1) if inception is not None else end - timedelta(days=1)
    if custom_start is None:
        raise InvalidPeriodError("start_date is required for a CUSTOM period")
    return custom_start


def compute_metrics(
    ledger: Ledger,
    period: PerformancePeriod,
    end: date,
    custom_start: date | None = None,
) -> PerformanceMetrics:
    """Absolute P&L (Section 4.2.1), TWR (4.2.2) and MWR/XIRR (4.2.3) over one period."""
    start = resolve_start(period, end, ledger.inception, custom_start)
    if start >= end:
        raise InvalidPeriodError("The period must start before it ends")

    start_value = value_portfolio(ledger, start).total_value
    end_value = value_portfolio(ledger, end).total_value
    flows = external_flows(ledger, start, end)
    net_flows = sum((amount for _, amount in flows), Decimal(0))
    absolute = end_value - start_value - net_flows

    realized = realized_pnl(ledger, start, end)
    income = income_total(ledger, start, end)
    costs = costs_total(ledger, start, end)

    twr, subs = twr_sub_periods(start, end, start_value, flows, lambda d: value_portfolio(ledger, d).total_value)
    days = (end - start).days

    investor_flows: list[tuple[date, Decimal]] = [(d, -a) for d, a in flows]
    if start_value > 0:
        investor_flows.append((start, -start_value))
    investor_flows.append((end, end_value))
    mwr = xirr(investor_flows)

    bench = benchmark_return(ledger, start, end)
    annualized = annualize(twr, days) if twr is not None else None

    return PerformanceMetrics(
        portfolio_id=ledger.portfolio_id,
        period=period,
        start_date=start,
        end_date=end,
        days=days,
        base_currency=ledger.base_currency,
        start_value=start_value,
        end_value=end_value,
        net_cash_flows=net_flows,
        absolute_pnl=absolute,
        realized_pnl=quantize(realized, Q4),
        income=income,
        fees_and_taxes=costs,
        unrealized_pnl_change=quantize(absolute - realized - income - costs, Q4),
        twr_pct=to_pct(twr),
        twr_annualized_pct=to_pct(annualized),
        mwr_xirr_pct=to_pct(mwr),
        benchmark_id=ledger.benchmark_ticker,
        benchmark_return_pct=to_pct(bench),
        excess_return_pct=to_pct(twr - bench) if twr is not None and bench is not None else None,
        sub_periods=[
            SubPeriodReturn(
                start_date=s.start,
                end_date=s.end,
                begin_value=s.begin_value,
                end_value=s.end_value,
                net_cash_flow=s.net_cash_flow,
                return_pct=to_pct(s.return_fraction),
            )
            for s in subs
        ],
        methodology_version=METHODOLOGY_VERSION,
    )


def snapshot_returns(ledger: Ledger, cut_off: date) -> dict[str, Decimal | None]:
    """TWR (MTD, YTD, 1Y, since inception) and inception XIRR for a valuation snapshot.

    A return that cannot be computed (e.g. a missing historical price) is stored as NULL rather
    than failing the valuation of the cut-off date itself.
    """
    wanted = {
        "twr_mtd": PerformancePeriod.MTD,
        "twr_ytd": PerformancePeriod.YTD,
        "twr_1y": PerformancePeriod.ONE_YEAR,
        "twr_inception": PerformancePeriod.INCEPTION,
    }
    result: dict[str, Decimal | None] = {}
    for column, period in wanted.items():
        try:
            metrics = compute_metrics(ledger, period, cut_off)
            result[column] = to_storable_pct(
                None if metrics.twr_pct is None else metrics.twr_pct / 100
            )
            if period is PerformancePeriod.INCEPTION:
                result["mwr_xirr"] = to_storable_pct(
                    None if metrics.mwr_xirr_pct is None else metrics.mwr_xirr_pct / 100
                )
        except (ValuationDataError, InvalidPeriodError):
            logger.warning("Return not computable for snapshot", extra={"column": column})
            result[column] = None
            if period is PerformancePeriod.INCEPTION:
                result["mwr_xirr"] = None
    return result


# -------------------------------------------------------------------------- comparison


def compare_dates(ledger: Ledger, date_a: date, date_b: date, top_n: int) -> PortfolioComparison:
    """Value delta, asset-allocation shifts and contribution by instrument between two cut-offs."""
    if date_a >= date_b:
        raise InvalidPeriodError("date_a must be earlier than date_b")
    a, b = value_portfolio(ledger, date_a), value_portfolio(ledger, date_b)

    def allocation(valued) -> dict[str, Decimal]:
        buckets: dict[str, Decimal] = defaultdict(Decimal)
        for p in valued.positions:
            buckets[ledger.instruments[p.instrument_id].asset_class.value] += p.market_value
        if valued.cash_balance:
            buckets[CASH_BUCKET] += valued.cash_balance
        return buckets

    alloc_a, alloc_b = allocation(a), allocation(b)

    def weight(value: Decimal, total: Decimal) -> Decimal:
        return quantize(value / total * 100, Q4) if total > 0 else Decimal(0)

    shifts = []
    for bucket in sorted(alloc_a.keys() | alloc_b.keys()):
        wa, wb = weight(alloc_a[bucket], a.total_value), weight(alloc_b[bucket], b.total_value)
        shifts.append(
            AllocationShift(
                bucket=bucket,
                value_a=alloc_a[bucket],
                value_b=alloc_b[bucket],
                weight_a_pct=wa,
                weight_b_pct=wb,
                weight_change_pp=wb - wa,
            )
        )

    flows = instrument_cash_flows(ledger, date_a, date_b)
    value_a = {p.instrument_id: p.market_value for p in a.positions}
    value_b = {p.instrument_id: p.market_value for p in b.positions}
    contributors: list[Contributor] = []
    for iid in value_a.keys() | value_b.keys() | flows.keys():
        instrument = ledger.instruments[iid]
        va, vb, cash = value_a.get(iid, Decimal(0)), value_b.get(iid, Decimal(0)), flows.get(iid, Decimal(0))
        contributors.append(
            Contributor(
                instrument_id=iid,
                ticker=instrument.ticker,
                name=instrument.name,
                asset_class=instrument.asset_class,
                value_a=va,
                value_b=vb,
                value_change=vb - va,
                net_cash_flow=cash,
                contribution=quantize(vb - va + cash, Q4),
            )
        )
    contributors.sort(key=lambda c: (-c.contribution, c.ticker))

    net_flows = sum((amount for _, amount in external_flows(ledger, date_a, date_b)), Decimal(0))
    delta = b.total_value - a.total_value
    return PortfolioComparison(
        portfolio_id=ledger.portfolio_id,
        base_currency=ledger.base_currency,
        date_a=date_a,
        date_b=date_b,
        value_a=a.total_value,
        value_b=b.total_value,
        value_delta=delta,
        value_delta_pct=to_pct(delta / a.total_value) if a.total_value > 0 else None,
        net_external_cash_flows=net_flows,
        absolute_pnl=delta - net_flows,
        cash_a=a.cash_balance,
        cash_b=b.cash_balance,
        allocation_shifts=shifts,
        top_contributors=[c for c in contributors if c.contribution > 0][:top_n],
        top_detractors=[c for c in reversed(contributors) if c.contribution < 0][:top_n],
    )


class PerformanceService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def metrics(
        self,
        portfolio: Portfolio,
        period: PerformancePeriod,
        end: date,
        custom_start: date | None = None,
    ) -> PerformanceMetrics:
        ledger = await load_ledger(self.session, portfolio, end)
        return compute_metrics(ledger, period, end, custom_start)

    async def compare(self, portfolio: Portfolio, date_a: date, date_b: date, top_n: int = 5) -> PortfolioComparison:
        ledger = await load_ledger(self.session, portfolio, date_b)
        return compare_dates(ledger, date_a, date_b, top_n)


