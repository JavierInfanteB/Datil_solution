import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, Numeric, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import KnowledgeLevel, LiquidityNeed, RiskProfileCategory, db_enum
from app.models.mixins import TZDateTime, UUIDPrimaryKeyMixin


class RiskProfile(UUIDPrimaryKeyMixin, Base):
    """Append-only history of a client's risk profile (RF-05)."""

    __tablename__ = "risk_profiles"
    __table_args__ = (
        CheckConstraint("risk_score >= 0 AND risk_score <= 100", name="risk_score_range"),
        CheckConstraint("investment_horizon_years > 0", name="horizon_positive"),
    )

    client_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), index=True, nullable=False
    )
    profile_category: Mapped[RiskProfileCategory] = mapped_column(
        db_enum(RiskProfileCategory, "risk_profile_category"), nullable=False
    )
    risk_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    investment_horizon_years: Mapped[int] = mapped_column(Integer, nullable=False)
    liquidity_need: Mapped[LiquidityNeed] = mapped_column(
        db_enum(LiquidityNeed, "liquidity_need"), nullable=False
    )
    knowledge_level: Mapped[KnowledgeLevel] = mapped_column(
        db_enum(KnowledgeLevel, "knowledge_level"), nullable=False
    )
    esg_preference: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    restricted_asset_classes: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    consent_signed_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    expires_at: Mapped[datetime | None] = mapped_column(TZDateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, server_default=func.now(), nullable=False
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
