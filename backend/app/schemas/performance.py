import uuid
from datetime import date
from decimal import Decimal
from enum import StrEnum

from app.models.enums import AssetClass
from app.schemas.common import ORMModel


class PerformancePeriod(StrEnum):
    MTD = "MTD"
    YTD = "YTD"
    ONE_YEAR = "1Y"
    INCEPTION = "INCEPTION"
    CUSTOM = "CUSTOM"


class SubPeriodReturn(ORMModel):
    """TWR sub-period delimited by external cash flows.

    `begin_value` is the portfolio value after the flow that opens the sub-period, `end_value`
    the value just before the flow that closes it. `net_cash_flow` is that closing flow.
    """

    start_date: date
    end_date: date
    begin_value: Decimal
    end_value: Decimal
    net_cash_flow: Decimal
    return_pct: Decimal | None  # None when the sub-period starts with a non-positive value


class PerformanceMetrics(ORMModel):
    """Performance of a portfolio over (start_date, end_date]. Percentages are in percent units
    (12.5 = 12.5%); money is in the portfolio base currency."""

    portfolio_id: uuid.UUID
    period: PerformancePeriod
    start_date: date
    end_date: date
    days: int
    base_currency: str
    start_value: Decimal
    end_value: Decimal
    net_cash_flows: Decimal
    absolute_pnl: Decimal  # end - start - net external cash flows
    realized_pnl: Decimal  # gains on sales, net of sale commission and tax
    income: Decimal  # dividends and coupons received
    fees_and_taxes: Decimal  # FEE / TAX transactions (negative = cost)
    unrealized_pnl_change: Decimal  # residual: price, FX and accrual effects
    twr_pct: Decimal | None
    twr_annualized_pct: Decimal | None  # only for periods of at least 365 days
    mwr_xirr_pct: Decimal | None  # annualized money-weighted return
    benchmark_id: str | None
    benchmark_return_pct: Decimal | None  # benchmark price return over the same dates
    excess_return_pct: Decimal | None  # twr_pct - benchmark_return_pct
    sub_periods: list[SubPeriodReturn]
    methodology_version: str


class AllocationShift(ORMModel):
    bucket: str  # asset class or CASH
    value_a: Decimal
    value_b: Decimal
    weight_a_pct: Decimal
    weight_b_pct: Decimal
    weight_change_pp: Decimal  # percentage points


class Contributor(ORMModel):
    instrument_id: uuid.UUID
    ticker: str
    name: str
    asset_class: AssetClass
    value_a: Decimal
    value_b: Decimal
    value_change: Decimal
    net_cash_flow: Decimal  # buys (-), sells (+), dividends and coupons (+) between the dates
    contribution: Decimal  # value_change + net_cash_flow


class PortfolioComparison(ORMModel):
    portfolio_id: uuid.UUID
    base_currency: str
    date_a: date
    date_b: date
    value_a: Decimal
    value_b: Decimal
    value_delta: Decimal
    value_delta_pct: Decimal | None
    net_external_cash_flows: Decimal
    absolute_pnl: Decimal
    cash_a: Decimal
    cash_b: Decimal
    allocation_shifts: list[AllocationShift]
    top_contributors: list[Contributor]
    top_detractors: list[Contributor]
