"""Pytest configuration and shared fixtures for the Investment Portfolio Platform."""

import os
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

# Ensure test environment variables are loaded before any application imports
os.environ.setdefault("APP_ENV", "testing")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-must-be-at-least-32-chars-long-for-hs256")
os.environ.setdefault("ACCESS_TOKEN_EXPIRE_MINUTES", "15")
os.environ.setdefault("REFRESH_TOKEN_EXPIRE_DAYS", "7")
os.environ.setdefault("POSTGRES_USER", "postgres")
os.environ.setdefault("POSTGRES_PASSWORD", "postgres")
os.environ.setdefault("POSTGRES_DB", "cartera_test")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "5432")

from app.core.auth import Principal, RoleCode
from app.models.enums import (
    AssetClass,
    KnowledgeLevel,
    LiquidityNeed,
    LiquidityTier,
    RiskProfileCategory,
    TransactionType,
)
from app.schemas.risk import RiskQuestionnaire
from app.services.finance_math import Holding, MarketData, OpeningHolding, PricePoint, TradeRecord
from app.services.risk_exposure import EffectiveLimits


@pytest.fixture
def sample_user_id() -> uuid.UUID:
    return uuid.UUID("11111111-1111-1111-1111-111111111111")


@pytest.fixture
def sample_client_id() -> uuid.UUID:
    return uuid.UUID("22222222-2222-2222-2222-222222222222")


@pytest.fixture
def sample_portfolio_id() -> uuid.UUID:
    return uuid.UUID("33333333-3333-3333-3333-333333333333")


@pytest.fixture
def sample_instrument_id() -> uuid.UUID:
    return uuid.UUID("44444444-4444-4444-4444-444444444444")


@pytest.fixture
def sample_instrument_id_2() -> uuid.UUID:
    return uuid.UUID("55555555-5555-5555-5555-555555555555")


@pytest.fixture
def sample_fx_table() -> dict[tuple[str, str], Decimal]:
    return {
        ("USD", "MXN"): Decimal("18.50"),
        ("EUR", "USD"): Decimal("1.08"),
    }


@pytest.fixture
def sample_market_data(
    sample_instrument_id: uuid.UUID,
    sample_instrument_id_2: uuid.UUID,
) -> MarketData:
    prices = {
        sample_instrument_id: [
            PricePoint(on=date(2025, 1, 1), value=Decimal("100.00"), currency="USD"),
            PricePoint(on=date(2025, 1, 15), value=Decimal("105.00"), currency="USD"),
            PricePoint(on=date(2025, 1, 31), value=Decimal("110.00"), currency="USD"),
        ],
        sample_instrument_id_2: [
            PricePoint(on=date(2025, 1, 1), value=Decimal("50.00"), currency="MXN"),
            PricePoint(on=date(2025, 1, 31), value=Decimal("52.00"), currency="MXN"),
        ],
    }
    fx = {
        ("USD", "MXN"): [
            (date(2025, 1, 1), Decimal("18.00")),
            (date(2025, 1, 15), Decimal("18.25")),
            (date(2025, 1, 31), Decimal("18.50")),
        ],
        ("EUR", "USD"): [
            (date(2025, 1, 1), Decimal("1.08")),
            (date(2025, 1, 31), Decimal("1.09")),
        ],
    }
    return MarketData(prices=prices, fx=fx, max_staleness_days=7)


@pytest.fixture
def sample_questionnaire_conservative() -> RiskQuestionnaire:
    return RiskQuestionnaire(
        investment_objective=1,
        loss_tolerance=1,
        market_drop_reaction=1,
        income_stability=1,
        investment_experience=1,
        investment_horizon_years=1,
        liquidity_need=LiquidityNeed.HIGH,
        knowledge_level=KnowledgeLevel.NOVICE,
    )


@pytest.fixture
def sample_questionnaire_balanced() -> RiskQuestionnaire:
    return RiskQuestionnaire(
        investment_objective=3,
        loss_tolerance=3,
        market_drop_reaction=3,
        income_stability=3,
        investment_experience=3,
        investment_horizon_years=5,
        liquidity_need=LiquidityNeed.MEDIUM,
        knowledge_level=KnowledgeLevel.INTERMEDIATE,
    )


@pytest.fixture
def sample_questionnaire_aggressive() -> RiskQuestionnaire:
    return RiskQuestionnaire(
        investment_objective=5,
        loss_tolerance=5,
        market_drop_reaction=5,
        income_stability=5,
        investment_experience=5,
        investment_horizon_years=10,
        liquidity_need=LiquidityNeed.LOW,
        knowledge_level=KnowledgeLevel.EXPERT,
    )


@pytest.fixture
def sample_effective_limits() -> EffectiveLimits:
    return EffectiveLimits(
        issuer_pct=Decimal("15.00"),
        sector_pct=Decimal("35.00"),
        foreign_currency_pct=Decimal("25.00"),
        equity_pct=Decimal("50.00"),
        derivative_pct=Decimal("5.00"),
        illiquid_pct=Decimal("10.00"),
        drawdown_pct=Decimal("-10.00"),
    )
