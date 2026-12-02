from datetime import date
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Integer, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import AssetClass, LiquidityTier, db_enum
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Instrument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "instruments"
    __table_args__ = (CheckConstraint("risk_tier BETWEEN 1 AND 5", name="risk_tier_range"),)

    ticker: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    isin: Mapped[str | None] = mapped_column(String(12), unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    asset_class: Mapped[AssetClass] = mapped_column(
        db_enum(AssetClass, "asset_class"), index=True, nullable=False
    )
    currency: Mapped[str] = mapped_column(
        ForeignKey("currencies.code", ondelete="RESTRICT"), nullable=False
    )
    issuer: Mapped[str | None] = mapped_column(String(255), index=True)
    sector: Mapped[str | None] = mapped_column(ForeignKey("sectors.code", ondelete="RESTRICT"))
    risk_tier: Mapped[int] = mapped_column(Integer, nullable=False)
    liquidity_tier: Mapped[LiquidityTier] = mapped_column(
        db_enum(LiquidityTier, "liquidity_tier"), nullable=False
    )
    maturity_date: Mapped[date | None] = mapped_column(Date)
    coupon_rate: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )
