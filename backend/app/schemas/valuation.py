import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Self

from pydantic import field_validator

from app.models.enums import AssetClass
from app.schemas.common import ORMModel, StrictInput

MIN_CUT_OFF_DATE = date(2000, 1, 1)


class ValuationRunRequest(StrictInput):
    portfolio_id: uuid.UUID
    cut_off_date: date

    @field_validator("cut_off_date")
    @classmethod
    def _cut_off_in_range(cls, value: date) -> date:
        if value < MIN_CUT_OFF_DATE or value > datetime.now(UTC).date():
            raise ValueError(f"cut_off_date must be between {MIN_CUT_OFF_DATE.isoformat()} and today")
        return value


class PositionValuationRead(ORMModel):
    """One valued position. Amounts are in the portfolio base currency; `market_price` is in
    the instrument currency and `fx_rate` converts it to the base currency.

    market_value = quantity * market_price * fx_rate + accrued_interest
    """

    instrument_id: uuid.UUID
    ticker: str
    name: str
    asset_class: AssetClass
    currency: str
    quantity: Decimal
    market_price: Decimal
    fx_rate: Decimal
    accrued_interest: Decimal
    market_value: Decimal
    cost_basis: Decimal
    unrealized_pnl: Decimal
    weight_pct: Decimal


class ValuationSummaryRead(ORMModel):
    """Immutable valuation snapshot. Return figures (`twr_*`, `mwr_xirr`) are percentages."""

    id: uuid.UUID
    portfolio_id: uuid.UUID
    cut_off_date: date
    base_currency: str
    total_asset_value: Decimal
    cash_balance: Decimal
    total_portfolio_value: Decimal
    total_cost_basis: Decimal
    unrealized_pnl: Decimal
    realized_pnl_ytd: Decimal
    twr_mtd: Decimal | None
    twr_ytd: Decimal | None
    twr_1y: Decimal | None
    twr_inception: Decimal | None
    mwr_xirr: Decimal | None
    methodology_version: str
    calculated_at: datetime

    @classmethod
    def from_snapshot(cls, snapshot: Any, base_currency: str) -> Self:
        data = {name: getattr(snapshot, name) for name in cls.model_fields if name != "base_currency"}
        return cls(**data, base_currency=base_currency)


class ValuationPositionsRead(ORMModel):
    snapshot_id: uuid.UUID
    portfolio_id: uuid.UUID
    cut_off_date: date
    base_currency: str
    cash_balance: Decimal
    total_portfolio_value: Decimal
    methodology_version: str
    positions: list[PositionValuationRead]
