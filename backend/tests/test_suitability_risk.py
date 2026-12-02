"""Unit tests for investor risk profiling, suitability rules, and risk limit monitoring (RF-05, RF-06, RF-07, RF-11).

Covers:
- Risk questionnaire scoring on 0-100 scale and category mapping
- Prudential caps (short horizon, high liquidity need, novice knowledge)
- Profile validity, expiration tracking, and renewal notices
- Pre-trade suitability evaluation (hard blocks vs soft warnings)
- Asset class restrictions and derivative prohibitions
- Horizon vs bond maturity compatibility checks
- Concentration limits evaluation (issuer, sector, currency, equity, derivative, illiquid)
- Portfolio drawdown detection against peak valuation
- Bond maturity milestones (30, 15, 3 days)
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.models import Instrument, RiskProfile
from app.models.enums import (
    AssetClass,
    FindingSeverity,
    KnowledgeLevel,
    LiquidityNeed,
    LiquidityTier,
    RiskProfileCategory,
)
from app.schemas.risk import LimitStatus, RiskQuestionnaire
from app.services.risk_exposure import EffectiveLimits, Exposures, Holding, compute_exposures
from app.services.risk_monitoring_service import (
    desired_alerts,
    evaluate_drawdown,
    evaluate_limits,
    evaluate_maturities,
    milestone_for,
)
from app.services.risk_service import (
    DEFAULT_PROFILE_MATRIX,
    PROFILE_MAX_TIER,
    ProfileLimits,
    category_for_score,
    days_to_expiry,
    is_expired,
    score_questionnaire,
)
from app.services.suitability_service import (
    check_allocation,
    check_horizon,
    check_profile,
    check_restrictions,
    check_risk_tier,
    years_to_maturity,
)


# ====================================================================================
# 1. Risk Questionnaire Scoring & Prudential Caps (RF-05)
# ====================================================================================


def test_questionnaire_scoring_boundaries():
    # Minimum score: all answers = 1 -> Score = 0.00 (Conservative)
    q_min = RiskQuestionnaire(
        investment_objective=1,
        loss_tolerance=1,
        market_drop_reaction=1,
        income_stability=1,
        investment_experience=1,
        investment_horizon_years=5,
        liquidity_need=LiquidityNeed.LOW,
        knowledge_level=KnowledgeLevel.ADVANCED,
    )
    res_min = score_questionnaire(q_min)
    assert res_min.risk_score == Decimal("0.00")
    assert res_min.score_category == RiskProfileCategory.CONSERVATIVE
    assert res_min.profile_category == RiskProfileCategory.CONSERVATIVE
    assert len(res_min.caps_applied) == 0

    # Middle score: all answers = 3 -> Score = 50.00 (Balanced)
    q_mid = RiskQuestionnaire(
        investment_objective=3,
        loss_tolerance=3,
        market_drop_reaction=3,
        income_stability=3,
        investment_experience=3,
        investment_horizon_years=5,
        liquidity_need=LiquidityNeed.MEDIUM,
        knowledge_level=KnowledgeLevel.INTERMEDIATE,
    )
    res_mid = score_questionnaire(q_mid)
    assert res_mid.risk_score == Decimal("50.00")
    assert res_mid.score_category == RiskProfileCategory.BALANCED
    assert res_mid.profile_category == RiskProfileCategory.BALANCED

    # Maximum score: all answers = 5 -> Score = 100.00 (Aggressive)
    q_max = RiskQuestionnaire(
        investment_objective=5,
        loss_tolerance=5,
        market_drop_reaction=5,
        income_stability=5,
        investment_experience=5,
        investment_horizon_years=10,
        liquidity_need=LiquidityNeed.LOW,
        knowledge_level=KnowledgeLevel.EXPERT,
    )
    res_max = score_questionnaire(q_max)
    assert res_max.risk_score == Decimal("100.00")
    assert res_max.score_category == RiskProfileCategory.AGGRESSIVE
    assert res_max.profile_category == RiskProfileCategory.AGGRESSIVE


def test_prudential_caps():
    # Aggressive raw score (100.00) with horizon < 3 years -> capped at MODERATE
    q_short_horizon = RiskQuestionnaire(
        investment_objective=5,
        loss_tolerance=5,
        market_drop_reaction=5,
        income_stability=5,
        investment_experience=5,
        investment_horizon_years=2,
        liquidity_need=LiquidityNeed.LOW,
        knowledge_level=KnowledgeLevel.EXPERT,
    )
    res1 = score_questionnaire(q_short_horizon)
    assert res1.score_category == RiskProfileCategory.AGGRESSIVE
    assert res1.profile_category == RiskProfileCategory.MODERATE
    assert "HORIZON_UNDER_3_YEARS" in res1.caps_applied

    # Aggressive raw score with High liquidity need -> capped at BALANCED
    q_high_liq = RiskQuestionnaire(
        investment_objective=5,
        loss_tolerance=5,
        market_drop_reaction=5,
        income_stability=5,
        investment_experience=5,
        investment_horizon_years=10,
        liquidity_need=LiquidityNeed.HIGH,
        knowledge_level=KnowledgeLevel.EXPERT,
    )
    res2 = score_questionnaire(q_high_liq)
    assert res2.profile_category == RiskProfileCategory.BALANCED
    assert "HIGH_LIQUIDITY_NEED" in res2.caps_applied

    # Aggressive raw score with Novice knowledge -> capped at BALANCED
    q_novice = RiskQuestionnaire(
        investment_objective=5,
        loss_tolerance=5,
        market_drop_reaction=5,
        income_stability=5,
        investment_experience=5,
        investment_horizon_years=10,
        liquidity_need=LiquidityNeed.LOW,
        knowledge_level=KnowledgeLevel.NOVICE,
    )
    res3 = score_questionnaire(q_novice)
    assert res3.profile_category == RiskProfileCategory.BALANCED
    assert "NOVICE_KNOWLEDGE" in res3.caps_applied


def test_profile_expiry_logic():
    now = datetime.now(UTC)
    active_profile = RiskProfile(expires_at=now + timedelta(days=100))
    expired_profile = RiskProfile(expires_at=now - timedelta(days=1))
    no_expiry_profile = RiskProfile(expires_at=None)

    assert is_expired(active_profile, now) is False
    assert is_expired(expired_profile, now) is True
    assert is_expired(no_expiry_profile, now) is True

    assert days_to_expiry(active_profile, now) == 99 or days_to_expiry(active_profile, now) == 100
    assert days_to_expiry(no_expiry_profile, now) is None


# ====================================================================================
# 2. Pre-Trade Suitability Evaluation (RF-06)
# ====================================================================================


def test_check_profile_findings():
    now = datetime.now(UTC)
    # Missing profile -> Hard block
    f_none = check_profile(None, now)
    assert len(f_none) == 1
    assert f_none[0].code == "NO_RISK_PROFILE"
    assert f_none[0].severity == FindingSeverity.HARD_BLOCK

    # Expired profile -> Warning
    p_expired = RiskProfile(expires_at=now - timedelta(days=5))
    f_exp = check_profile(p_expired, now)
    assert len(f_exp) == 1
    assert f_exp[0].code == "PROFILE_EXPIRED"
    assert f_exp[0].severity == FindingSeverity.WARNING


def test_check_restrictions():
    profile = RiskProfile(restricted_asset_classes=["DERIVATIVE", "CRYPTO"])
    instrument_deriv = Instrument(asset_class=AssetClass.DERIVATIVE)
    instrument_equity = Instrument(asset_class=AssetClass.EQUITY)

    # Restricted asset -> Hard block
    f_block = check_restrictions(profile, instrument_deriv)
    assert len(f_block) == 1
    assert f_block[0].code == "RESTRICTED_ASSET_CLASS"
    assert f_block[0].severity == FindingSeverity.HARD_BLOCK

    # Allowed asset -> No findings
    f_allow = check_restrictions(profile, instrument_equity)
    assert len(f_allow) == 0


def test_check_risk_tier_conservative_vs_growth():
    inst_tier_4 = Instrument(risk_tier=4, asset_class=AssetClass.EQUITY)
    inst_derivative = Instrument(risk_tier=2, asset_class=AssetClass.DERIVATIVE)

    p_conservative = RiskProfile(profile_category=RiskProfileCategory.CONSERVATIVE)
    p_growth = RiskProfile(profile_category=RiskProfileCategory.GROWTH)

    # Conservative client (max tier 1) with Tier 4 -> Hard block
    f_cons = check_risk_tier(p_conservative, inst_tier_4, max_tier=1)
    assert any(f.code == "RISK_TIER_EXCEEDED" and f.severity == FindingSeverity.HARD_BLOCK for f in f_cons)

    # Conservative client attempting a derivative -> Hard block
    f_cons_deriv = check_risk_tier(p_conservative, inst_derivative, max_tier=1)
    assert any(f.code == "DERIVATIVE_PROHIBITED" and f.severity == FindingSeverity.HARD_BLOCK for f in f_cons_deriv)

    # Growth client (max tier 4) with Tier 5 -> Soft warning (overridable)
    inst_tier_5 = Instrument(risk_tier=5, asset_class=AssetClass.EQUITY)
    f_growth = check_risk_tier(p_growth, inst_tier_5, max_tier=4)
    assert any(f.code == "RISK_TIER_EXCEEDED" and f.severity == FindingSeverity.WARNING for f in f_growth)


def test_check_horizon_and_liquidity():
    today = date(2025, 1, 1)
    inst_bond = Instrument(
        maturity_date=date(2035, 1, 1),  # 10 years
        liquidity_tier=LiquidityTier.LOW,
    )
    p_short = RiskProfile(
        investment_horizon_years=3,  # Horizon 3 < 10
        liquidity_need=LiquidityNeed.HIGH,  # High liquidity vs Low tier
    )

    findings = check_horizon(p_short, inst_bond, today)
    codes = {f.code for f in findings}
    assert "MATURITY_BEYOND_HORIZON" in codes
    assert "LIQUIDITY_MISMATCH" in codes
    assert all(f.severity == FindingSeverity.WARNING for f in findings)


def test_check_allocation_concentration_limits(sample_effective_limits: EffectiveLimits):
    inst_apple = Instrument(
        id=uuid.uuid4(),
        ticker="AAPL",
        asset_class=AssetClass.EQUITY,
        issuer="Apple Inc.",
        sector="TECHNOLOGY",
        liquidity_tier=LiquidityTier.HIGH,
    )
    # Post-trade exposures: Apple = 20% (limit 15%), Technology = 40% (limit 35%), Equity = 60% (limit 50%)
    exposures = Exposures(
        issuer={"Apple Inc.": Decimal("20.00")},
        sector={"TECHNOLOGY": Decimal("40.00")},
        equity=Decimal("60.00"),
        derivative=Decimal("0.00"),
        illiquid=Decimal("0.00"),
        foreign_currency=Decimal("10.00"),
    )
    findings = check_allocation(inst_apple, exposures, sample_effective_limits)
    codes = {f.code for f in findings}
    assert "ISSUER_LIMIT_EXCEEDED" in codes
    assert "SECTOR_LIMIT_EXCEEDED" in codes
    assert "EQUITY_LIMIT_EXCEEDED" in codes


# ====================================================================================
# 3. Risk Monitoring, Drawdown & Alert Triggers (RF-07, RF-11)
# ====================================================================================


def test_evaluate_drawdown():
    peak_val = Decimal("1000000.00")
    peak_dt = date(2024, 6, 1)
    threshold = Decimal("-10.00")

    # Current value down 5% (950,000) -> OK (no breach)
    d_ok = evaluate_drawdown(peak_val, peak_dt, Decimal("950000.00"), date(2025, 1, 1), threshold)
    assert d_ok.status == LimitStatus.OK
    assert d_ok.drawdown_pct == Decimal("-5.0000")

    # Current value down 15% (850,000) -> BREACH
    d_breach = evaluate_drawdown(peak_val, peak_dt, Decimal("850000.00"), date(2025, 1, 1), threshold)
    assert d_breach.status == LimitStatus.BREACH
    assert d_breach.drawdown_pct == Decimal("-15.0000")


def test_evaluate_maturities_and_milestones():
    today = date(2025, 1, 1)
    holdings = [
        Holding(
            instrument_id=uuid.uuid4(),
            ticker="BONO_NEAR",
            asset_class=AssetClass.FIXED_INCOME_GOV,
            currency="MXN",
            issuer="Gobierno",
            sector="GOVERNMENT",
            liquidity_tier=LiquidityTier.HIGH,
            maturity_date=date(2025, 1, 16),  # 15 days away
            market_value=Decimal("500000.00"),
        ),
        Holding(
            instrument_id=uuid.uuid4(),
            ticker="BONO_FAR",
            asset_class=AssetClass.FIXED_INCOME_GOV,
            currency="MXN",
            issuer="Gobierno",
            sector="GOVERNMENT",
            liquidity_tier=LiquidityTier.HIGH,
            maturity_date=date(2026, 1, 1),  # 365 days away (outside 30-day notice)
            market_value=Decimal("500000.00"),
        ),
    ]
    items = evaluate_maturities(holdings, today)
    assert len(items) == 1
    assert items[0].ticker == "BONO_NEAR"
    assert items[0].days_to_maturity == 15
    assert items[0].milestone_days == 15


def test_desired_alerts_generation(sample_effective_limits: EffectiveLimits):
    holdings = [
        Holding(
            instrument_id=uuid.uuid4(),
            ticker="AAPL",
            asset_class=AssetClass.EQUITY,
            currency="USD",
            issuer="Apple Inc.",
            sector="TECHNOLOGY",
            liquidity_tier=LiquidityTier.HIGH,
            maturity_date=None,
            market_value=Decimal("200000.00"),
        ),
    ]
    total_value = Decimal("1000000.00")
    # Limit checks with Apple at 20% (Limit 15%)
    limit_checks = evaluate_limits(holdings, total_value, "USD", sample_effective_limits)
    # Drawdown breached (-15%)
    drawdown = evaluate_drawdown(
        Decimal("1200000.00"), date(2024, 6, 1), total_value, date(2025, 1, 1), Decimal("-10.00")
    )

    alerts, keep = desired_alerts(limit_checks, drawdown, maturities=[])
    types = {a.alert_type for a in alerts}
    assert any(a.alert_type.value == "CONCENTRATION_LIMIT" for a in alerts)
    assert any(a.alert_type.value == "DRAWDOWN_THRESHOLD" for a in alerts)
