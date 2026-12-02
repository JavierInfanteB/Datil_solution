import uuid
from datetime import datetime
from typing import Annotated

from pydantic import Field

from app.models.enums import PortfolioStatus, PortfolioStrategy
from app.schemas.common import ORMModel, StrictInput

CurrencyCode = Annotated[str, Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")]


class PortfolioCreate(StrictInput):
    account_id: uuid.UUID
    portfolio_code: Annotated[str, Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9\-_]+$")]
    portfolio_name: Annotated[str, Field(min_length=1, max_length=255)]
    base_currency: CurrencyCode = "MXN"
    strategy: PortfolioStrategy
    benchmark_id: Annotated[str | None, Field(max_length=50)] = None
    status: PortfolioStatus = PortfolioStatus.ACTIVE


class PortfolioUpdate(StrictInput):
    portfolio_name: Annotated[str | None, Field(min_length=1, max_length=255)] = None
    strategy: PortfolioStrategy | None = None
    benchmark_id: Annotated[str | None, Field(max_length=50)] = None
    status: PortfolioStatus | None = None


class PortfolioRead(ORMModel):
    id: uuid.UUID
    account_id: uuid.UUID
    portfolio_code: str
    portfolio_name: str
    base_currency: str
    strategy: PortfolioStrategy
    benchmark_id: str | None
    status: PortfolioStatus
    created_at: datetime
    updated_at: datetime
