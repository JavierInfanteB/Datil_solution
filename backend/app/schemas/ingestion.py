"""Validation layer for CSV/JSON batch ingestion (RF-02).

Each row is validated on its own so that one bad row is reported (with its row number)
without discarding the diagnostics for the rest of the batch.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import Field, field_validator, model_validator

from app.models.enums import (
    IngestionBatchType,
    IngestionFormat,
    IngestionStatus,
    PriceSource,
    TransactionStatus,
    TransactionType,
)
from app.schemas.common import ORMModel, StrictInput

# Hard cap per batch so a single upload cannot exhaust memory.
MAX_BATCH_ROWS = 10_000

CurrencyCode = Annotated[str, Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")]
Ticker = Annotated[str, Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9._\-]+$")]
Quantity = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=6)]
Amount = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=4)]

# Transaction types that must reference an instrument.
INSTRUMENT_TYPES = frozenset(
    {TransactionType.BUY, TransactionType.SELL, TransactionType.DIVIDEND, TransactionType.COUPON}
)
TRADE_TYPES = frozenset({TransactionType.BUY, TransactionType.SELL})


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _not_in_future(value: date) -> date:
    if value > datetime.now(UTC).date():
        raise ValueError("date must not be in the future")
    return value


class TransactionRow(StrictInput):
    portfolio_id: uuid.UUID
    transaction_type: TransactionType
    ticker: Ticker | None = None
    quantity: Quantity = Decimal(0)
    price: Quantity = Decimal(0)
    # Derived as quantity * price for trades when omitted.
    gross_amount: Amount | None = None
    commission: Amount = Decimal(0)
    tax: Amount = Decimal(0)
    currency: CurrencyCode
    trade_date: datetime
    settlement_date: datetime | None = None
    status: TransactionStatus = TransactionStatus.SETTLED

    @field_validator("trade_date", "settlement_date")
    @classmethod
    def _aware(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _as_utc(value)

    @model_validator(mode="after")
    def _check_consistency(self) -> "TransactionRow":
        kind = self.transaction_type
        if kind in INSTRUMENT_TYPES and not self.ticker:
            raise ValueError(f"ticker is required for {kind.value} transactions")
        if kind not in INSTRUMENT_TYPES and self.ticker:
            raise ValueError(f"ticker must be empty for {kind.value} transactions")
        if kind in TRADE_TYPES:
            if self.quantity <= 0:
                raise ValueError("quantity must be greater than zero for trades")
            if self.price <= 0:
                raise ValueError("price must be greater than zero for trades")
        elif self.gross_amount is None or self.gross_amount <= 0:
            raise ValueError(f"gross_amount must be greater than zero for {kind.value} transactions")
        if self.settlement_date and self.settlement_date < self.trade_date:
            raise ValueError("settlement_date must not precede trade_date")
        return self


class MarketPriceRow(StrictInput):
    ticker: Ticker
    price_date: date
    close_price: Quantity
    currency: CurrencyCode
    source: PriceSource

    check_not_future = field_validator("price_date")(_not_in_future)


class ExchangeRateRow(StrictInput):
    base_currency: CurrencyCode
    quote_currency: CurrencyCode
    rate_date: date
    rate: Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=6)]
    source: PriceSource

    check_not_future = field_validator("rate_date")(_not_in_future)

    @model_validator(mode="after")
    def _distinct(self) -> "ExchangeRateRow":
        if self.base_currency == self.quote_currency:
            raise ValueError("base_currency and quote_currency must differ")
        return self


class BatchPayload(StrictInput):
    """JSON body of an ingestion request. Rows are validated individually by the service."""

    rows: Annotated[list[Any], Field(min_length=1, max_length=MAX_BATCH_ROWS)]


class RowError(ORMModel):
    row: int
    field: str | None = None
    message: str


class IngestionBatchRead(ORMModel):
    id: uuid.UUID
    batch_type: IngestionBatchType
    source_format: IngestionFormat
    file_hash: str
    status: IngestionStatus
    total_rows: int
    accepted_rows: int
    rejected_rows: int
    duplicate_rows: int
    submitted_by: uuid.UUID | None
    created_at: datetime
    completed_at: datetime | None


class IngestionBatchDetail(IngestionBatchRead):
    errors: list[RowError]
