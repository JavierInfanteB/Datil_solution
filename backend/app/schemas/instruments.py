import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import Field

from app.models.enums import AssetClass, LiquidityTier
from app.schemas.common import ORMModel, StrictInput

CurrencyCode = Annotated[str, Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")]
Ticker = Annotated[str, Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9._\-]+$")]
Isin = Annotated[str, Field(min_length=12, max_length=12, pattern=r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")]
RiskTier = Annotated[int, Field(ge=1, le=5)]
CouponRate = Annotated[Decimal, Field(ge=0, le=100, max_digits=8, decimal_places=4)]


class InstrumentCreate(StrictInput):
    ticker: Ticker
    isin: Isin | None = None
    name: Annotated[str, Field(min_length=1, max_length=255)]
    asset_class: AssetClass
    currency: CurrencyCode
    issuer: Annotated[str | None, Field(max_length=255)] = None
    sector: Annotated[str | None, Field(max_length=100)] = None
    risk_tier: RiskTier
    liquidity_tier: LiquidityTier
    maturity_date: date | None = None
    coupon_rate: CouponRate | None = None
    is_active: bool = True


class InstrumentUpdate(StrictInput):
    isin: Isin | None = None
    name: Annotated[str | None, Field(min_length=1, max_length=255)] = None
    asset_class: AssetClass | None = None
    currency: CurrencyCode | None = None
    issuer: Annotated[str | None, Field(max_length=255)] = None
    sector: Annotated[str | None, Field(max_length=100)] = None
    risk_tier: RiskTier | None = None
    liquidity_tier: LiquidityTier | None = None
    maturity_date: date | None = None
    coupon_rate: CouponRate | None = None
    is_active: bool | None = None


class InstrumentRead(ORMModel):
    id: uuid.UUID
    ticker: str
    isin: str | None
    name: str
    asset_class: AssetClass
    currency: str
    issuer: str | None
    sector: str | None
    risk_tier: int
    liquidity_tier: LiquidityTier
    maturity_date: date | None
    coupon_rate: Decimal | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
