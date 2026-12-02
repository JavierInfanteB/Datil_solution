"""Read models that feed the role portals (RF-08): scoped portfolios, movements, history, FX."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from app.models.enums import (
    ClientSegment,
    ClientStatus,
    PriceSource,
    ReconciliationStatus,
    TransactionStatus,
    TransactionType,
)
from app.schemas.common import ORMModel
from app.schemas.portfolios import PortfolioRead


class ScopedPortfolioRead(PortfolioRead):
    """A portfolio together with the (non-sensitive) identity of its owner."""

    client_id: uuid.UUID
    client_code: str
    client_name: str


class ClientSummary(ORMModel):
    """Client row for portals. Never carries the tax id."""

    id: uuid.UUID
    client_code: str
    first_name: str
    last_name: str
    segment: ClientSegment
    status: ClientStatus
    advisor_id: uuid.UUID | None


class TransactionRead(ORMModel):
    id: uuid.UUID
    portfolio_id: uuid.UUID
    instrument_id: uuid.UUID | None
    ticker: str | None
    transaction_type: TransactionType
    quantity: Decimal
    price: Decimal
    gross_amount: Decimal
    commission: Decimal
    tax: Decimal
    net_amount: Decimal
    currency: str
    trade_date: datetime
    settlement_date: datetime | None
    status: TransactionStatus
    reconciliation_status: ReconciliationStatus


class ValuationHistoryPoint(ORMModel):
    cut_off_date: date
    total_portfolio_value: Decimal
    cash_balance: Decimal
    unrealized_pnl: Decimal
    twr_ytd: Decimal | None
    twr_inception: Decimal | None


class ExchangeRateRead(ORMModel):
    id: uuid.UUID
    base_currency: str
    quote_currency: str
    rate_date: date
    rate: Decimal
    source: PriceSource
