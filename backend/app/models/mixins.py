"""Reusable column mixins and precision types."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Numeric, func, text
from sqlalchemy.orm import Mapped, mapped_column

# Precision types from Section 3 of the plan.
QUANTITY = Numeric(18, 6)  # quantities, prices, FX rates
AMOUNT = Numeric(18, 4)  # monetary amounts
PCT_WEIGHT = Numeric(7, 4)  # up to 999.9999 so a 100% weight fits
PCT_LIMIT = Numeric(6, 2)
RETURN_PCT = Numeric(8, 4)

TZDateTime = DateTime(timezone=True)


class UUIDPrimaryKeyMixin:
    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )
