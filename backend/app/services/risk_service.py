"""Client risk profiling (RF-05).

A questionnaire is scored on a 0-100 scale and mapped to one of five profile categories
(Section 4.3). Prudential caps then lower the category when the client's horizon, liquidity
need or knowledge do not support the appetite they declared. Profiles are append-only: a new
assessment adds a row, and the newest row is the current profile. Each profile is valid for
365 days and must be renewed after that.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import NamedTuple

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal, RoleCode
from app.models import Client, RiskProfile, RiskRule
from app.models.enums import (
    AuditAction,
    KnowledgeLevel,
    LiquidityNeed,
    RiskProfileCategory,
)
from app.schemas.risk import RiskProfileCreate, RiskQuestionnaire, RiskScoreResult
from app.services import audit_service

logger = logging.getLogger(__name__)

PROFILE_VALIDITY_DAYS = 365
# A review notice is raised this many days before the profile expires.
PROFILE_EXPIRY_NOTICE_DAYS = 30

_Q2 = Decimal("0.01")

# Questionnaire weights (sum = 100). Every answer contributes weight * (answer - 1) / 4.
SCORE_WEIGHTS: dict[str, int] = {
    "investment_objective": 25,
    "loss_tolerance": 25,
    "market_drop_reaction": 20,
    "income_stability": 15,
    "investment_experience": 15,
}

# Upper bound (inclusive) of the score range of each category.
CATEGORY_UPPER_BOUNDS: tuple[tuple[Decimal, RiskProfileCategory], ...] = (
    (Decimal(20), RiskProfileCategory.CONSERVATIVE),
    (Decimal(40), RiskProfileCategory.MODERATE),
    (Decimal(60), RiskProfileCategory.BALANCED),
    (Decimal(80), RiskProfileCategory.GROWTH),
    (Decimal(100), RiskProfileCategory.AGGRESSIVE),
)

PROFILE_ORDER: tuple[RiskProfileCategory, ...] = (
    RiskProfileCategory.CONSERVATIVE,
    RiskProfileCategory.MODERATE,
    RiskProfileCategory.BALANCED,
    RiskProfileCategory.GROWTH,
    RiskProfileCategory.AGGRESSIVE,
)

# Highest instrument risk tier each profile may hold (Section 4.3: profile n -> tiers 1..n).
PROFILE_MAX_TIER: dict[RiskProfileCategory, int] = {
    category: tier for tier, category in enumerate(PROFILE_ORDER, start=1)
}


class ProfileLimits(NamedTuple):
    """Section 4.3 suitability matrix row (percentages of portfolio value)."""

    max_tier: int
    max_equity_pct: Decimal
    max_derivative_pct: Decimal
    max_illiquid_pct: Decimal


# Defaults used when no active `risk_rules` row exists for a profile category.
DEFAULT_PROFILE_MATRIX: dict[RiskProfileCategory, ProfileLimits] = {
    RiskProfileCategory.CONSERVATIVE: ProfileLimits(1, Decimal(10), Decimal(0), Decimal(0)),
    RiskProfileCategory.MODERATE: ProfileLimits(2, Decimal(25), Decimal(0), Decimal(5)),
    RiskProfileCategory.BALANCED: ProfileLimits(3, Decimal(50), Decimal(5), Decimal(10)),
    RiskProfileCategory.GROWTH: ProfileLimits(4, Decimal(80), Decimal(15), Decimal(20)),
    RiskProfileCategory.AGGRESSIVE: ProfileLimits(5, Decimal(100), Decimal(30), Decimal(35)),
}


async def load_profile_limits(session: AsyncSession, category: RiskProfileCategory) -> ProfileLimits:
    """Matrix row for `category`: the active `risk_rules` row wins, field by field, over the defaults."""
    default = DEFAULT_PROFILE_MATRIX[category]
    rule = await session.scalar(
        select(RiskRule)
        .where(RiskRule.profile_category == category, RiskRule.is_active.is_(True))
        .order_by(RiskRule.rule_code)
        .limit(1)
    )
    if rule is None:
        return default
    return ProfileLimits(
        max_tier=rule.max_risk_tier if rule.max_risk_tier is not None else default.max_tier,
        max_equity_pct=rule.max_equity_pct if rule.max_equity_pct is not None else default.max_equity_pct,
        max_derivative_pct=(
            rule.max_derivative_pct if rule.max_derivative_pct is not None else default.max_derivative_pct
        ),
        max_illiquid_pct=(
            rule.max_illiquid_pct if rule.max_illiquid_pct is not None else default.max_illiquid_pct
        ),
    )


def client_in_scope(client: Client, principal: Principal) -> bool:
    """Object-level access: a CLIENT sees only themselves, an ADVISOR only their own clients.

    Every other role that reaches the endpoint (risk, operations, portfolio manager, auditor,
    admin) is already limited by the endpoint's role guard.
    """
    if principal.role is RoleCode.CLIENT:
        return client.user_id == principal.user_id
    if principal.role is RoleCode.ADVISOR:
        return client.advisor_id == principal.user_id
    return True


class ClientNotFoundError(Exception):
    """The client does not exist."""


class ProfileNotFoundError(Exception):
    """The client has no risk profile on record."""


def category_for_score(score: Decimal) -> RiskProfileCategory:
    for upper, category in CATEGORY_UPPER_BOUNDS:
        if score <= upper:
            return category
    return RiskProfileCategory.AGGRESSIVE


def _cap(
    category: RiskProfileCategory, ceiling: RiskProfileCategory
) -> RiskProfileCategory:
    return min(category, ceiling, key=PROFILE_ORDER.index)


def score_questionnaire(q: RiskQuestionnaire) -> RiskScoreResult:
    """Pure scoring: weighted 0-100 score, implied category and prudential caps."""
    components = {
        name: (Decimal(weight) * (getattr(q, name) - 1) / 4).quantize(_Q2)
        for name, weight in SCORE_WEIGHTS.items()
    }
    score = min(sum(components.values(), Decimal(0)), Decimal(100)).quantize(_Q2)
    implied = category_for_score(score)

    final = implied
    caps: list[str] = []

    def apply(ceiling: RiskProfileCategory, reason: str) -> None:
        nonlocal final
        capped = _cap(final, ceiling)
        if capped != final:
            caps.append(reason)
            final = capped

    if q.investment_horizon_years < 3:
        apply(RiskProfileCategory.MODERATE, "HORIZON_UNDER_3_YEARS")
    if q.liquidity_need is LiquidityNeed.HIGH:
        apply(RiskProfileCategory.BALANCED, "HIGH_LIQUIDITY_NEED")
    if q.knowledge_level is KnowledgeLevel.NOVICE:
        apply(RiskProfileCategory.BALANCED, "NOVICE_KNOWLEDGE")

    return RiskScoreResult(
        risk_score=score,
        score_category=implied,
        profile_category=final,
        caps_applied=caps,
        component_scores=components,
    )


class RiskProfilingService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _client(self, client_id: uuid.UUID) -> Client:
        client = await self.session.get(Client, client_id)
        if client is None:
            raise ClientNotFoundError
        return client

    async def history(self, client_id: uuid.UUID) -> list[RiskProfile]:
        """All profiles of the client, newest first."""
        await self._client(client_id)
        rows = await self.session.scalars(
            select(RiskProfile)
            .where(RiskProfile.client_id == client_id)
            .order_by(RiskProfile.created_at.desc(), RiskProfile.id)
        )
        return list(rows)

    async def current(self, client_id: uuid.UUID) -> RiskProfile:
        """Most recent profile (it may be expired; see `is_expired`)."""
        await self._client(client_id)
        profile = await self.latest(client_id)
        if profile is None:
            raise ProfileNotFoundError
        return profile

    async def latest(self, client_id: uuid.UUID) -> RiskProfile | None:
        return await self.session.scalar(
            select(RiskProfile)
            .where(RiskProfile.client_id == client_id)
            .order_by(RiskProfile.created_at.desc(), RiskProfile.id)
            .limit(1)
        )

    async def create(
        self,
        client_id: uuid.UUID,
        payload: RiskProfileCreate,
        *,
        actor_id: uuid.UUID,
        actor_role: str,
        request: Request | None = None,
    ) -> tuple[RiskProfile, RiskScoreResult]:
        """Score the questionnaire and append a new profile (previous ones are kept as history)."""
        await self._client(client_id)
        scoring = score_questionnaire(payload.questionnaire)

        now = datetime.now(UTC)
        q = payload.questionnaire
        profile = RiskProfile(
            client_id=client_id,
            profile_category=scoring.profile_category,
            risk_score=scoring.risk_score,
            investment_horizon_years=q.investment_horizon_years,
            liquidity_need=q.liquidity_need,
            knowledge_level=q.knowledge_level,
            esg_preference=payload.esg_preference,
            restricted_asset_classes=[c.value for c in payload.restricted_asset_classes],
            consent_signed_at=payload.consent_signed_at or now,
            expires_at=now + timedelta(days=PROFILE_VALIDITY_DAYS),
            created_at=now,
            created_by=actor_id,
        )
        self.session.add(profile)
        await self.session.flush()

        await audit_service.record(
            self.session,
            action=AuditAction.CREATE,
            entity_name="RiskProfile",
            entity_id=profile.id,
            actor_id=actor_id,
            actor_role=actor_role,
            request=request,
            after=audit_service.snapshot(profile),
            calculation_inputs={
                "client_id": client_id,
                "questionnaire": q.model_dump(mode="json"),
                "scoring": scoring.model_dump(mode="json"),
            },
        )
        await self.session.commit()
        logger.info(
            "Risk profile created",
            extra={"client_id": str(client_id), "category": scoring.profile_category.value},
        )
        return profile, scoring


def is_expired(profile: RiskProfile, now: datetime | None = None) -> bool:
    """A profile without an expiry date is treated as expired (it must be renewed)."""
    now = now or datetime.now(UTC)
    return profile.expires_at is None or profile.expires_at <= now


def days_to_expiry(profile: RiskProfile, now: datetime | None = None) -> int | None:
    if profile.expires_at is None:
        return None
    now = now or datetime.now(UTC)
    return (profile.expires_at - now).days


__all__ = [
    "DEFAULT_PROFILE_MATRIX",
    "PROFILE_EXPIRY_NOTICE_DAYS",
    "PROFILE_MAX_TIER",
    "PROFILE_ORDER",
    "PROFILE_VALIDITY_DAYS",
    "ClientNotFoundError",
    "ProfileLimits",
    "ProfileNotFoundError",
    "RiskProfilingService",
    "category_for_score",
    "client_in_scope",
    "days_to_expiry",
    "is_expired",
    "load_profile_limits",
    "score_questionnaire",
]
