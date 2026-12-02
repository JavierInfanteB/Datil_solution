import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import (
    ReconciliationStatus,
    TransactionStatus,
    TransactionType,
    db_enum,
)
from app.models.mixins import AMOUNT, QUANTITY, TZDateTime, TimestampMixin, UUIDPrimaryKeyMixin


class Transaction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("quantity >= 0", name="quantity_non_negative"),
        Index("ix_transactions_portfolio_trade_date", "portfolio_id", "trade_date"),
    )

    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("portfolios.id", ondelete="RESTRICT"), nullable=False
    )
    # NULL for pure cash movements (DEPOSIT / WITHDRAWAL / FEE / TAX).
    instrument_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("instruments.id", ondelete="RESTRICT"), index=True
    )
    transaction_type: Mapped[TransactionType] = mapped_column(
        db_enum(TransactionType, "transaction_type"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(QUANTITY, default=Decimal(0), nullable=False)
    price: Mapped[Decimal] = mapped_column(QUANTITY, default=Decimal(0), nullable=False)
    gross_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    commission: Mapped[Decimal] = mapped_column(AMOUNT, default=Decimal(0), nullable=False)
    tax: Mapped[Decimal] = mapped_column(AMOUNT, default=Decimal(0), nullable=False)
    net_amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    currency: Mapped[str] = mapped_column(
        ForeignKey("currencies.code", ondelete="RESTRICT"), nullable=False
    )
    trade_date: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    settlement_date: Mapped[datetime | None] = mapped_column(TZDateTime)
    status: Mapped[TransactionStatus] = mapped_column(
        db_enum(TransactionStatus, "transaction_status"),
        default=TransactionStatus.PENDING,
        nullable=False,
        index=True,
    )
    reconciliation_status: Mapped[ReconciliationStatus] = mapped_column(
        db_enum(ReconciliationStatus, "reconciliation_status"),
        default=ReconciliationStatus.UNMATCHED,
        nullable=False,
        index=True,
    )
