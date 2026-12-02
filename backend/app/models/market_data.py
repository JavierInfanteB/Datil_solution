import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import PriceSource, db_enum
from app.models.mixins import QUANTITY, TZDateTime, UUIDPrimaryKeyMixin


class MarketPrice(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "market_prices"
    __table_args__ = (
        UniqueConstraint("instrument_id", "price_date", "source", name="instrument_date_source"),
        CheckConstraint("close_price >= 0", name="close_price_non_negative"),
    )

    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False
    )
    price_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    close_price: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    currency: Mapped[str] = mapped_column(
        ForeignKey("currencies.code", ondelete="RESTRICT"), nullable=False
    )
    source: Mapped[PriceSource] = mapped_column(db_enum(PriceSource, "price_source"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, server_default=func.now(), nullable=False
    )


class ExchangeRate(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "exchange_rates"
    __table_args__ = (
        UniqueConstraint(
            "base_currency", "quote_currency", "rate_date", "source", name="uq_exchange_rates_pair_date_source"
        ),
        CheckConstraint("rate > 0", name="rate_positive"),
        CheckConstraint("base_currency <> quote_currency", name="distinct_currencies"),
    )

    base_currency: Mapped[str] = mapped_column(
        ForeignKey("currencies.code", ondelete="RESTRICT"), nullable=False
    )
    quote_currency: Mapped[str] = mapped_column(
        ForeignKey("currencies.code", ondelete="RESTRICT"), nullable=False
    )
    rate_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    rate: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    source: Mapped[PriceSource] = mapped_column(db_enum(PriceSource, "price_source"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, server_default=func.now(), nullable=False
    )
