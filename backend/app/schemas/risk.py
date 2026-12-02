"""Risk profiling, suitability and concentration monitoring schemas (RF-05, RF-06, RF-07)."""

import enum
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import Field, computed_field, field_validator, model_validator

from app.models.enums import (
    AssetClass,
    KnowledgeLevel,
    LiquidityNeed,
    RiskProfileCategory,
)
from app.schemas.alerts import AlertRead
from app.schemas.common import ORMModel, StrictInput

# 1 (lowest risk appetite) .. 5 (highest) answer scale used by the questionnaire.
Answer = Annotated[int, Field(ge=1, le=5)]


# ------------------------------------------------------------------ risk questionnaire


class RiskQuestionnaire(StrictInput):
    """Suitability questionnaire. Each scored answer is on a 1-5 scale (5 = highest risk appetite)."""

    investment_objective: Answer
    loss_tolerance: Answer
    market_drop_reaction: Answer
    income_stability: Answer
    investment_experience: Answer
    investment_horizon_years: Annotated[int, Field(ge=1, le=60)]
    liquidity_need: LiquidityNeed
    knowledge_level: KnowledgeLevel


class RiskScoreResult(ORMModel):
    """Outcome of scoring a questionnaire (no persistence)."""

    risk_score: Decimal
    score_category: RiskProfileCategory  # category implied by the raw score
    profile_category: RiskProfileCategory  # final category after the prudential caps
    caps_applied: list[str]
    component_scores: dict[str, Decimal]


class RiskProfileCreate(StrictInput):
    """Evaluate a questionnaire and store the resulting profile as a new history entry."""

    questionnaire: RiskQuestionnaire
    esg_preference: bool = False
    restricted_asset_classes: list[AssetClass] = Field(default_factory=list, max_length=len(AssetClass))
    consent_signed: bool
    consent_signed_at: datetime | None = None

    @field_validator("consent_signed")
    @classmethod
    def _consent_required(cls, value: bool) -> bool:
        if not value:
            raise ValueError("the client's signed consent is required to register a risk profile")
        return value

    @field_validator("consent_signed_at")
    @classmethod
    def _consent_not_future(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("consent_signed_at must include a timezone")
        if value > datetime.now(UTC):
            raise ValueError("consent_signed_at cannot be in the future")
        return value

    @field_validator("restricted_asset_classes")
    @classmethod
    def _unique_classes(cls, value: list[AssetClass]) -> list[AssetClass]:
        return list(dict.fromkeys(value))


class RiskProfileRead(ORMModel):
    id: uuid.UUID
    client_id: uuid.UUID
    profile_category: RiskProfileCategory
    risk_score: Decimal
    investment_horizon_years: int
    liquidity_need: LiquidityNeed
    knowledge_level: KnowledgeLevel
    esg_preference: bool
    restricted_asset_classes: list[str]
    consent_signed_at: datetime | None
    expires_at: datetime | None
    created_at: datetime
    created_by: uuid.UUID | None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_expired(self) -> bool:
        return self.expires_at is None or self.expires_at <= datetime.now(UTC)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def days_to_expiry(self) -> int | None:
        if self.expires_at is None:
            return None
        return (self.expires_at - datetime.now(UTC)).days


class RiskProfileHistoryRead(ORMModel):
    """Current profile plus the append-only history (newest first)."""

    current: RiskProfileRead
    history: list[RiskProfileRead]


class RiskProfileCreated(ORMModel):
    profile: RiskProfileRead
    scoring: RiskScoreResult


# ----------------------------------------------------------------------- suitability


class FindingSeverity(enum.StrEnum):
    HARD_BLOCK = "HARD_BLOCK"
    WARNING = "WARNING"


class SuitabilityCheckRequest(StrictInput):
    client_id: uuid.UUID
    instrument_id: uuid.UUID
    # Both are needed to evaluate the post-trade allocation limits (Condition 3).
    portfolio_id: uuid.UUID | None = None
    proposed_amount: Annotated[Decimal | None, Field(gt=0, max_digits=18, decimal_places=4)] = None

    @model_validator(mode="after")
    def _amount_needs_portfolio(self) -> "SuitabilityCheckRequest":
        if (self.proposed_amount is None) != (self.portfolio_id is None):
            raise ValueError("portfolio_id and proposed_amount must be provided together")
        return self


class SuitabilityFinding(ORMModel):
    code: str
    severity: FindingSeverity
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class SuitabilityCheckResult(ORMModel):
    passed: bool
    hard_block: bool
    # An override is only possible when there are warnings and no hard block.
    requires_override: bool
    blocks: list[SuitabilityFinding]
    warnings: list[SuitabilityFinding]
    details: dict[str, Any]


class SuitabilityOverrideRequest(SuitabilityCheckRequest):
    """Advisor exception for soft warnings: written justification plus client consent."""

    justification: Annotated[str, Field(min_length=20, max_length=2000)]
    client_consent_acknowledged: bool
    consent_reference: Annotated[str | None, Field(min_length=1, max_length=100)] = None

    @field_validator("client_consent_acknowledged")
    @classmethod
    def _consent_required(cls, value: bool) -> bool:
        if not value:
            raise ValueError("client acknowledgment is required to override a suitability warning")
        return value


class SuitabilityOverrideResult(ORMModel):
    override_id: uuid.UUID  # id of the SUITABILITY_OVERRIDE audit event
    check: SuitabilityCheckResult
    alert: AlertRead | None = None
    overridden_at: datetime


# ------------------------------------------------------------- concentration monitoring


class LimitStatus(enum.StrEnum):
    OK = "OK"
    BREACH = "BREACH"


class LimitCheck(ORMModel):
    rule: str  # e.g. ISSUER, SECTOR, FOREIGN_CURRENCY, EQUITY, ILLIQUID, DERIVATIVE
    subject: str | None = None  # issuer / sector / currency name when the rule is per-subject
    limit_pct: Decimal
    actual_pct: Decimal
    status: LimitStatus

    @computed_field  # type: ignore[prop-decorator]
    @property
    def headroom_pct(self) -> Decimal:
        return self.limit_pct - self.actual_pct


class DrawdownCheck(ORMModel):
    peak_value: Decimal
    peak_date: date
    current_value: Decimal
    current_date: date
    drawdown_pct: Decimal  # <= 0
    threshold_pct: Decimal  # <= 0
    status: LimitStatus


class MaturityItem(ORMModel):
    instrument_id: uuid.UUID
    ticker: str
    maturity_date: date
    days_to_maturity: int
    market_value: Decimal
    milestone_days: int | None  # 30 / 15 / 3 when a notice is due, else None


class RiskEvaluationResult(ORMModel):
    portfolio_id: uuid.UUID
    as_of: date
    snapshot_id: uuid.UUID
    total_portfolio_value: Decimal
    base_currency: str
    profile_category: RiskProfileCategory | None
    limits: list[LimitCheck]
    drawdown: DrawdownCheck | None
    maturities: list[MaturityItem]
    breaches: int
    alerts_created: list[AlertRead]
    alerts_updated: list[AlertRead]
    alerts_closed: int


class RiskEvaluateRequest(StrictInput):
    as_of: date | None = None
