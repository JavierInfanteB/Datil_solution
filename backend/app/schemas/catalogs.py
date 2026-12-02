from datetime import datetime
from typing import Annotated

from pydantic import Field

from app.schemas.common import ORMModel, StrictInput

Code3 = Annotated[str, Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")]
CodeStr = Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[A-Z0-9_]+$")]


class CurrencyBase(StrictInput):
    name: Annotated[str, Field(min_length=1, max_length=100)]
    symbol: Annotated[str | None, Field(max_length=8)] = None
    decimals: Annotated[int, Field(ge=0, le=8)] = 2
    is_active: bool = True


class CurrencyCreate(CurrencyBase):
    code: Code3


class CurrencyUpdate(StrictInput):
    name: Annotated[str | None, Field(min_length=1, max_length=100)] = None
    symbol: Annotated[str | None, Field(max_length=8)] = None
    decimals: Annotated[int | None, Field(ge=0, le=8)] = None
    is_active: bool | None = None


class CurrencyRead(ORMModel, CurrencyBase):
    code: str
    created_at: datetime


class SectorBase(StrictInput):
    name: Annotated[str, Field(min_length=1, max_length=150)]
    description: str | None = None
    is_active: bool = True


class SectorCreate(SectorBase):
    code: CodeStr


class SectorUpdate(StrictInput):
    name: Annotated[str | None, Field(min_length=1, max_length=150)] = None
    description: str | None = None
    is_active: bool | None = None


class SectorRead(ORMModel, SectorBase):
    code: str
    created_at: datetime


class AssetClassBase(StrictInput):
    name: Annotated[str, Field(min_length=1, max_length=150)]
    description: str | None = None
    default_risk_tier: Annotated[int, Field(ge=1, le=5)]
    is_active: bool = True


class AssetClassUpdate(StrictInput):
    name: Annotated[str | None, Field(min_length=1, max_length=150)] = None
    description: str | None = None
    default_risk_tier: Annotated[int | None, Field(ge=1, le=5)] = None
    is_active: bool | None = None


class AssetClassRead(ORMModel, AssetClassBase):
    code: str
    created_at: datetime
