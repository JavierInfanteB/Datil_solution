import uuid
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import ClientSegment, RiskProfileCategory, db_enum
from app.models.mixins import PCT_LIMIT, TimestampMixin, UUIDPrimaryKeyMixin


class PortfolioLimit(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Concentration limits scoped to one portfolio or to a whole client segment (RF-07)."""

    __tablename__ = "portfolio_limits"
    __table_args__ = (
        CheckConstraint(
            "portfolio_id IS NOT NULL OR segment IS NOT NULL", name="scope_required"
        ),
        CheckConstraint(
            "max_issuer_pct BETWEEN 0 AND 100 AND max_equity_pct BETWEEN 0 AND 100 "
            "AND max_illiquid_pct BETWEEN 0 AND 100 AND max_foreign_currency_pct BETWEEN 0 AND 100",
            name="pct_range",
        ),
        CheckConstraint("max_drawdown_pct BETWEEN -100 AND 0", name="drawdown_range"),
    )

    portfolio_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("portfolios.id", ondelete="CASCADE"), index=True
    )
    segment: Mapped[ClientSegment | None] = mapped_column(
        db_enum(ClientSegment, "client_segment"), index=True
    )
    rule_code: Mapped[str] = mapped_column(String(50), nullable=False)
    max_issuer_pct: Mapped[Decimal] = mapped_column(PCT_LIMIT, nullable=False)
    max_equity_pct: Mapped[Decimal] = mapped_column(PCT_LIMIT, nullable=False)
    max_illiquid_pct: Mapped[Decimal] = mapped_column(PCT_LIMIT, nullable=False)
    max_foreign_currency_pct: Mapped[Decimal] = mapped_column(PCT_LIMIT, nullable=False)
    max_drawdown_pct: Mapped[Decimal] = mapped_column(PCT_LIMIT, nullable=False)


class RiskRule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Suitability / eligibility rule with a dynamic JSONB definition (RF-06)."""

    __tablename__ = "risk_rules"
    __table_args__ = (
        CheckConstraint(
            "max_risk_tier IS NULL OR max_risk_tier BETWEEN 1 AND 5", name="max_risk_tier_range"
        ),
    )

    rule_code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    profile_category: Mapped[RiskProfileCategory | None] = mapped_column(
        db_enum(RiskProfileCategory, "risk_profile_category"), index=True
    )
    max_risk_tier: Mapped[int | None] = mapped_column(Integer)
    max_equity_pct: Mapped[Decimal | None] = mapped_column(PCT_LIMIT)
    max_derivative_pct: Mapped[Decimal | None] = mapped_column(PCT_LIMIT)
    max_illiquid_pct: Mapped[Decimal | None] = mapped_column(PCT_LIMIT)
    definition: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )
