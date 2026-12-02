import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import (
    AMOUNT,
    PCT_WEIGHT,
    QUANTITY,
    RETURN_PCT,
    TZDateTime,
    UUIDPrimaryKeyMixin,
)


class ValuationSnapshot(UUIDPrimaryKeyMixin, Base):
    """Reproducible valuation run for a portfolio at a cut-off date (RF-03/04/09)."""

    __tablename__ = "valuation_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "portfolio_id", "cut_off_date", "methodology_version", name="uq_valuation_snapshots_portfolio_cutoff_method"
        ),
        Index("ix_valuation_snapshots_portfolio_cutoff", "portfolio_id", "cut_off_date"),
    )

    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("portfolios.id", ondelete="RESTRICT"), nullable=False
    )
    cut_off_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_asset_value: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    cash_balance: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    total_portfolio_value: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    total_cost_basis: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    unrealized_pnl: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    realized_pnl_ytd: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    twr_mtd: Mapped[Decimal | None] = mapped_column(RETURN_PCT)
    twr_ytd: Mapped[Decimal | None] = mapped_column(RETURN_PCT)
    twr_1y: Mapped[Decimal | None] = mapped_column(RETURN_PCT)
    twr_inception: Mapped[Decimal | None] = mapped_column(RETURN_PCT)
    mwr_xirr: Mapped[Decimal | None] = mapped_column(RETURN_PCT)
    methodology_version: Mapped[str] = mapped_column(String(20), nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)


class ValuationPosition(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "valuation_positions"

    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("valuation_snapshots.id", ondelete="CASCADE"), index=True, nullable=False
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    market_price: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    fx_rate: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    accrued_interest: Mapped[Decimal] = mapped_column(AMOUNT, default=Decimal(0), nullable=False)
    market_value: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    cost_basis: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    unrealized_pnl: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    weight_pct: Mapped[Decimal] = mapped_column(PCT_WEIGHT, nullable=False)
