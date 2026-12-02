"""AI-powered insight schemas: portfolio commentary and plain-language alert explanations."""

import enum
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field, field_validator

from app.models.enums import AlertSeverity, AlertType
from app.schemas.common import ORMModel, StrictInput
from app.schemas.performance import PerformancePeriod

Language = Literal["es", "en"]


class InsightAudience(enum.StrEnum):
    """Who the narrative is written for; it drives tone and level of technical detail."""

    CLIENT = "CLIENT"
    ADVISOR = "ADVISOR"


class InsightSource(enum.StrEnum):
    """Where the text came from: the LLM provider or the deterministic template fallback."""

    LLM = "LLM"
    FALLBACK = "FALLBACK"


# ------------------------------------------------------------------ portfolio commentary


class PortfolioCommentaryRequest(StrictInput):
    portfolio_id: uuid.UUID
    as_of: date | None = None  # latest valuation snapshot at or before this date
    period: PerformancePeriod = PerformancePeriod.MTD
    audience: InsightAudience = InsightAudience.CLIENT
    language: Language = "es"

    @field_validator("period")
    @classmethod
    def _no_custom_period(cls, value: PerformancePeriod) -> PerformancePeriod:
        if value is PerformancePeriod.CUSTOM:
            raise ValueError("CUSTOM periods are not supported for AI commentary")
        return value


class PortfolioCommentary(ORMModel):
    """Narrative sections generated from validated portfolio figures (never from raw user text)."""

    portfolio_id: uuid.UUID
    as_of: date
    period: PerformancePeriod
    audience: InsightAudience
    language: Language
    review_summary: str  # Portfolio Review Summary
    performance_narrative: str  # drivers of return, top contributors / detractors
    risk_and_concentration_brief: str  # Risk & Concentration Brief
    key_points: list[str]
    source: InsightSource
    model: str | None  # LLM identifier when source is LLM, otherwise None
    generated_at: datetime
    disclaimer: str


# ---------------------------------------------------------------------- alert explanation


class AlertExplanationRequest(StrictInput):
    alert_id: uuid.UUID
    audience: InsightAudience = InsightAudience.CLIENT
    language: Language = "es"


class AlertExplanation(ORMModel):
    """Plain-language rationale for a compliance / suitability alert."""

    alert_id: uuid.UUID
    alert_type: AlertType
    severity: AlertSeverity
    audience: InsightAudience
    language: Language
    explanation: str
    why_it_matters: str
    recommended_actions: list[Annotated[str, Field(min_length=1)]]
    source: InsightSource
    model: str | None
    generated_at: datetime
    disclaimer: str


# ------------------------------------------------------------------ chatbot interaction


class AIChatRequest(StrictInput):
    message: Annotated[str, Field(min_length=1, max_length=1000)]
    portfolio_id: uuid.UUID | None = None
    language: Language = "es"


class AIChatResponse(ORMModel):
    reply: str
    suggested_actions: list[str] = Field(default_factory=list)
    contact_advisor: bool = False
    advisor_name: str | None = None
    source: InsightSource = InsightSource.FALLBACK
    generated_at: datetime


# ------------------------------------------------------- structured LLM output (internal)


class CommentaryDraft(ORMModel):
    """JSON the LLM must return for a portfolio commentary; validated before use."""

    review_summary: Annotated[str, Field(min_length=1, max_length=2000)]
    performance_narrative: Annotated[str, Field(min_length=1, max_length=2000)]
    risk_and_concentration_brief: Annotated[str, Field(min_length=1, max_length=2000)]
    key_points: Annotated[list[Annotated[str, Field(min_length=1, max_length=400)]], Field(min_length=1, max_length=6)]


class AlertExplanationDraft(ORMModel):
    """JSON the LLM must return for an alert explanation; validated before use."""

    explanation: Annotated[str, Field(min_length=1, max_length=2000)]
    why_it_matters: Annotated[str, Field(min_length=1, max_length=1000)]
    recommended_actions: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=400)]], Field(min_length=1, max_length=5)
    ]
