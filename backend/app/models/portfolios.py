import uuid

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import PortfolioStatus, PortfolioStrategy, db_enum
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Portfolio(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "portfolios"
    __table_args__ = (UniqueConstraint("account_id", "portfolio_code", name="uq_portfolios_account_code"),)

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    portfolio_code: Mapped[str] = mapped_column(String(50), nullable=False)
    portfolio_name: Mapped[str] = mapped_column(String(255), nullable=False)
    base_currency: Mapped[str] = mapped_column(
        ForeignKey("currencies.code", ondelete="RESTRICT"),
        default="MXN",
        server_default="MXN",
        nullable=False,
    )
    strategy: Mapped[PortfolioStrategy] = mapped_column(
        db_enum(PortfolioStrategy, "portfolio_strategy"), nullable=False
    )
    benchmark_id: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[PortfolioStatus] = mapped_column(
        db_enum(PortfolioStatus, "portfolio_status"),
        default=PortfolioStatus.ACTIVE,
        server_default=PortfolioStatus.ACTIVE.value,
        nullable=False,
    )
