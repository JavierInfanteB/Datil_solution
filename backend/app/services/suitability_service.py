"""Pre-trade and continuous suitability checks (RF-06, Section 4.3).

Conditions evaluated for a proposed purchase:
1. Risk tier      - instrument risk tier vs the highest tier the client's profile allows.
2. Time horizon   - instrument maturity vs the client's investment horizon (plus liquidity need).
3. Concentration  - post-trade weights vs the limits in force (only for the rules the trade touches).
Plus the client's restricted asset classes and the validity of the risk profile.

Failure handling:
- HARD_BLOCK: restricted asset class, derivatives for a CONSERVATIVE client, tier above a
  CONSERVATIVE client's ceiling, no risk profile, inactive instrument or client. Cannot be overridden.
- WARNING: everything else. An advisor may override with a written justification and the client's
  acknowledgment; the override is appended to the immutable audit trail as `SUITABILITY_OVERRIDE`.
"""

import logging
import uuid
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Alert, Client, Instrument, RiskProfile
from app.models.enums import (
    AlertSeverity,
    AlertStatus,
    AlertType,
    AssetClass,
    AuditAction,
    AuditStatus,
    ClientStatus,
    LiquidityNeed,
    LiquidityTier,
    RiskProfileCategory,
)
from app.schemas.alerts import AlertRead
from app.schemas.risk import (
    FindingSeverity,
    SuitabilityCheckRequest,
    SuitabilityCheckResult,
    SuitabilityFinding,
    SuitabilityOverrideRequest,
    SuitabilityOverrideResult,
)
from app.services import audit_service
from app.services.risk_exposure import (
    SECTOR_EXEMPT,
    EffectiveLimits,
    Exposures,
    Holding,
    compute_exposures,
    is_private_issuer,
    latest_snapshot,
    load_holdings,
    load_portfolio_context,
    resolve_limits,
)
from app.services.risk_service import (
    ClientNotFoundError,
    RiskProfilingService,
    days_to_expiry,
    is_expired,
    load_profile_limits,
)

logger = logging.getLogger(__name__)

DAYS_PER_YEAR = Decimal("365.25")


class InstrumentNotFoundError(Exception):
    """The instrument does not exist."""


class PortfolioNotFoundError(Exception):
    """The portfolio does not exist."""


class PortfolioClientMismatchError(Exception):
    """The portfolio does not belong to the client being assessed."""


class HardBlockError(Exception):
    """The proposal violates a hard rule and cannot be overridden."""

    def __init__(self, result: SuitabilityCheckResult) -> None:
        super().__init__("suitability hard block")
        self.result = result


class NothingToOverrideError(Exception):
    """The proposal passes all checks, so there is no exception to record."""


def _finding(code: str, severity: FindingSeverity, message: str, **details: Any) -> SuitabilityFinding:
    return SuitabilityFinding(code=code, severity=severity, message=message, details=details)


def _block(code: str, message: str, **details: Any) -> SuitabilityFinding:
    return _finding(code, FindingSeverity.HARD_BLOCK, message, **details)


def _warn(code: str, message: str, **details: Any) -> SuitabilityFinding:
    return _finding(code, FindingSeverity.WARNING, message, **details)


def years_to_maturity(maturity: date, today: date) -> Decimal:
    return (Decimal((maturity - today).days) / DAYS_PER_YEAR).quantize(Decimal("0.01"))


# ------------------------------------------------------------------- individual rules


def check_profile(profile: RiskProfile | None, now: datetime) -> list[SuitabilityFinding]:
    if profile is None:
        return [_block("NO_RISK_PROFILE", "The client has no risk profile; complete the questionnaire first")]
    if is_expired(profile, now):
        return [
            _warn(
                "PROFILE_EXPIRED",
                "The client's risk profile is older than 365 days and must be renewed",
                expires_at=profile.expires_at.isoformat() if profile.expires_at else None,
                days_to_expiry=days_to_expiry(profile, now),
            )
        ]
    return []


def check_restrictions(profile: RiskProfile, instrument: Instrument) -> list[SuitabilityFinding]:
    if instrument.asset_class.value in set(profile.restricted_asset_classes):
        return [
            _block(
                "RESTRICTED_ASSET_CLASS",
                f"The client excluded the asset class {instrument.asset_class.value}",
                asset_class=instrument.asset_class.value,
            )
        ]
    return []


def check_risk_tier(
    profile: RiskProfile, instrument: Instrument, max_tier: int
) -> list[SuitabilityFinding]:
    findings: list[SuitabilityFinding] = []
    conservative = profile.profile_category is RiskProfileCategory.CONSERVATIVE

    if instrument.asset_class is AssetClass.DERIVATIVE and conservative:
        findings.append(
            _block(
                "DERIVATIVE_PROHIBITED",
                "Derivatives are prohibited for CONSERVATIVE profiles",
                profile_category=profile.profile_category.value,
            )
        )
    if instrument.risk_tier > max_tier:
        make = _block if conservative else _warn
        findings.append(
            make(
                "RISK_TIER_EXCEEDED",
                f"Instrument risk tier {instrument.risk_tier} exceeds the maximum tier {max_tier} "
                f"allowed for a {profile.profile_category.value} profile",
                instrument_risk_tier=instrument.risk_tier,
                max_allowed_tier=max_tier,
                profile_category=profile.profile_category.value,
            )
        )
    return findings


def check_horizon(profile: RiskProfile, instrument: Instrument, today: date) -> list[SuitabilityFinding]:
    findings: list[SuitabilityFinding] = []
    if instrument.maturity_date is not None and instrument.maturity_date > today:
        years = years_to_maturity(instrument.maturity_date, today)
        if years > profile.investment_horizon_years:
            findings.append(
                _warn(
                    "MATURITY_BEYOND_HORIZON",
                    f"Instrument matures in {years} years, beyond the client's "
                    f"{profile.investment_horizon_years}-year horizon",
                    years_to_maturity=str(years),
                    investment_horizon_years=profile.investment_horizon_years,
                    maturity_date=instrument.maturity_date.isoformat(),
                )
            )
    if profile.liquidity_need is LiquidityNeed.HIGH and instrument.liquidity_tier is LiquidityTier.LOW:
        findings.append(
            _warn(
                "LIQUIDITY_MISMATCH",
                "Low-liquidity instrument for a client with a high liquidity need",
                liquidity_tier=instrument.liquidity_tier.value,
                liquidity_need=profile.liquidity_need.value,
            )
        )
    return findings


def check_allocation(
    instrument: Instrument,
    exposures: Exposures,
    limits: EffectiveLimits,
) -> list[SuitabilityFinding]:
    """Post-trade weight vs limit, restricted to the rules the instrument participates in."""
    findings: list[SuitabilityFinding] = []

    def over(rule: str, actual: Decimal, limit: Decimal, subject: str | None = None) -> None:
        if actual > limit:
            label = f"{rule} ({subject})" if subject else rule
            findings.append(
                _warn(
                    f"{rule}_LIMIT_EXCEEDED",
                    f"Post-trade {label} exposure {actual}% exceeds the {limit}% limit",
                    rule=rule,
                    subject=subject,
                    post_trade_pct=str(actual),
                    limit_pct=str(limit),
                )
            )

    if is_private_issuer(instrument.asset_class, instrument.issuer):
        over("ISSUER", exposures.issuer.get(instrument.issuer, Decimal(0)), limits.issuer_pct, instrument.issuer)
    if instrument.sector is not None and instrument.sector not in SECTOR_EXEMPT:
        over("SECTOR", exposures.sector.get(instrument.sector, Decimal(0)), limits.sector_pct, instrument.sector)
    if instrument.asset_class in (AssetClass.EQUITY, AssetClass.ETF):
        over("EQUITY", exposures.equity, limits.equity_pct)
    if instrument.asset_class is AssetClass.DERIVATIVE:
        over("DERIVATIVE", exposures.derivative, limits.derivative_pct)
    if instrument.liquidity_tier is LiquidityTier.LOW:
        over("ILLIQUID", exposures.illiquid, limits.illiquid_pct)
    return findings


def with_proposed_purchase(holdings: list[Holding], instrument: Instrument, amount: Decimal) -> list[Holding]:
    """Holdings after buying `amount` (portfolio base currency) of `instrument`."""
    out: list[Holding] = []
    found = False
    for h in holdings:
        if h.instrument_id == instrument.id:
            out.append(replace(h, market_value=h.market_value + amount))
            found = True
        else:
            out.append(h)
    if not found:
        out.append(
            Holding(
                instrument_id=instrument.id,
                ticker=instrument.ticker,
                asset_class=instrument.asset_class,
                currency=instrument.currency,
                issuer=instrument.issuer,
                sector=instrument.sector,
                liquidity_tier=instrument.liquidity_tier,
                maturity_date=instrument.maturity_date,
                market_value=amount,
            )
        )
    return out


# --------------------------------------------------------------------------- engine


class SuitabilityEngine:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def check(self, payload: SuitabilityCheckRequest) -> SuitabilityCheckResult:
        client, instrument = await self._load(payload.client_id, payload.instrument_id)
        now = datetime.now(UTC)

        blocks: list[SuitabilityFinding] = []
        warnings: list[SuitabilityFinding] = []
        details: dict[str, Any] = {
            "client_id": str(client.id),
            "instrument": {
                "id": str(instrument.id),
                "ticker": instrument.ticker,
                "asset_class": instrument.asset_class.value,
                "risk_tier": instrument.risk_tier,
                "liquidity_tier": instrument.liquidity_tier.value,
                "maturity_date": instrument.maturity_date.isoformat() if instrument.maturity_date else None,
            },
            "checked_at": now.isoformat(),
        }

        def collect(findings: list[SuitabilityFinding]) -> None:
            for f in findings:
                (blocks if f.severity is FindingSeverity.HARD_BLOCK else warnings).append(f)

        if client.status is not ClientStatus.ACTIVE:
            collect([_block("CLIENT_NOT_ACTIVE", "The client is not active", client_status=client.status.value)])
        if not instrument.is_active:
            collect([_block("INSTRUMENT_INACTIVE", "The instrument is not active for trading")])

        profile = await RiskProfilingService(self.session).latest(client.id)
        collect(check_profile(profile, now))

        if profile is not None:
            profile_limits = await load_profile_limits(self.session, profile.profile_category)
            details["profile"] = {
                "category": profile.profile_category.value,
                "risk_score": str(profile.risk_score),
                "max_allowed_tier": profile_limits.max_tier,
                "investment_horizon_years": profile.investment_horizon_years,
                "expired": is_expired(profile, now),
            }
            collect(check_restrictions(profile, instrument))
            collect(check_risk_tier(profile, instrument, profile_limits.max_tier))
            collect(check_horizon(profile, instrument, now.date()))

            if payload.portfolio_id is not None and payload.proposed_amount is not None:
                collect(
                    await self._check_allocation(
                        client, instrument, profile_limits, payload, details
                    )
                )

        hard_block = bool(blocks)
        return SuitabilityCheckResult(
            passed=not blocks and not warnings,
            hard_block=hard_block,
            requires_override=bool(warnings) and not hard_block,
            blocks=blocks,
            warnings=warnings,
            details=details,
        )

    async def _check_allocation(
        self,
        client: Client,
        instrument: Instrument,
        profile_limits: Any,
        payload: SuitabilityCheckRequest,
        details: dict[str, Any],
    ) -> list[SuitabilityFinding]:
        assert payload.portfolio_id is not None and payload.proposed_amount is not None
        context = await load_portfolio_context(self.session, payload.portfolio_id)
        if context is None:
            raise PortfolioNotFoundError
        portfolio, owner = context
        if owner.id != client.id:
            raise PortfolioClientMismatchError

        snapshot = await latest_snapshot(self.session, portfolio.id)
        if snapshot is None:
            return [
                _warn(
                    "ALLOCATION_NOT_VERIFIABLE",
                    "No valuation snapshot exists, so post-trade concentration cannot be verified",
                    portfolio_id=str(portfolio.id),
                )
            ]

        amount = payload.proposed_amount
        holdings = await load_holdings(self.session, snapshot.id)
        # A purchase beyond the available cash is funded with new money, which grows the portfolio.
        new_money = max(amount - snapshot.cash_balance, Decimal(0))
        new_total = snapshot.total_portfolio_value + new_money
        exposures = compute_exposures(
            with_proposed_purchase(holdings, instrument, amount), new_total, portfolio.base_currency
        )
        limits = await resolve_limits(self.session, portfolio.id, client.segment, profile_limits)

        details["allocation"] = {
            "portfolio_id": str(portfolio.id),
            "snapshot_cut_off_date": snapshot.cut_off_date.isoformat(),
            "base_currency": portfolio.base_currency,
            "proposed_amount": str(amount),
            "post_trade_total_value": str(new_total),
            "post_trade_equity_pct": str(exposures.equity),
            "post_trade_derivative_pct": str(exposures.derivative),
            "post_trade_illiquid_pct": str(exposures.illiquid),
        }
        findings = check_allocation(instrument, exposures, limits)
        if instrument.currency != portfolio.base_currency:
            actual = exposures.foreign_currency
            if actual > limits.foreign_currency_pct:
                findings.append(
                    _warn(
                        "FOREIGN_CURRENCY_LIMIT_EXCEEDED",
                        f"Post-trade foreign-currency exposure {actual}% exceeds the "
                        f"{limits.foreign_currency_pct}% limit",
                        rule="FOREIGN_CURRENCY",
                        post_trade_pct=str(actual),
                        limit_pct=str(limits.foreign_currency_pct),
                    )
                )
        return findings

    async def _load(self, client_id: uuid.UUID, instrument_id: uuid.UUID) -> tuple[Client, Instrument]:
        client = await self.session.get(Client, client_id)
        if client is None:
            raise ClientNotFoundError
        instrument = await self.session.get(Instrument, instrument_id)
        if instrument is None:
            raise InstrumentNotFoundError
        return client, instrument

    async def override(
        self,
        payload: SuitabilityOverrideRequest,
        *,
        actor_id: uuid.UUID,
        actor_role: str,
        request: Request | None = None,
    ) -> SuitabilityOverrideResult:
        """Record an advisor exception for soft warnings. Hard blocks can never be overridden."""
        check = await self.check(SuitabilityCheckRequest(**payload.model_dump(
            include={"client_id", "instrument_id", "portfolio_id", "proposed_amount"}
        )))
        if check.hard_block:
            await self._audit(payload, check, actor_id, actor_role, request, rejected=True)
            raise HardBlockError(check)
        if not check.warnings:
            raise NothingToOverrideError

        now = datetime.now(UTC)
        audit = await self._audit(payload, check, actor_id, actor_role, request, rejected=False, now=now)

        alert: Alert | None = None
        if payload.portfolio_id is not None:
            codes = ", ".join(w.code for w in check.warnings)
            alert = Alert(
                portfolio_id=payload.portfolio_id,
                alert_type=AlertType.SUITABILITY_BREACH,
                severity=AlertSeverity.WARNING,
                title="Suitability exception approved by advisor",
                description=f"Override of: {codes}. Instrument {check.details['instrument']['ticker']}.",
                status=AlertStatus.OVERRIDDEN,
                resolution_notes=payload.justification,
                resolved_by=actor_id,
                created_at=now,
                resolved_at=now,
            )
            self.session.add(alert)
            await self.session.flush()

        await self.session.commit()
        logger.info(
            "Suitability override recorded",
            extra={"client_id": str(payload.client_id), "warnings": len(check.warnings)},
        )
        return SuitabilityOverrideResult(
            override_id=audit.id,
            check=check,
            alert=AlertRead.model_validate(alert) if alert is not None else None,
            overridden_at=now,
        )

    async def _audit(
        self,
        payload: SuitabilityOverrideRequest,
        check: SuitabilityCheckResult,
        actor_id: uuid.UUID,
        actor_role: str,
        request: Request | None,
        *,
        rejected: bool,
        now: datetime | None = None,
    ):
        entry = await audit_service.record(
            self.session,
            action=AuditAction.SUITABILITY_OVERRIDE,
            entity_name="SuitabilityOverride",
            entity_id=payload.client_id,
            actor_id=actor_id,
            actor_role=actor_role,
            request=request,
            after={
                "instrument_id": payload.instrument_id,
                "portfolio_id": payload.portfolio_id,
                "proposed_amount": payload.proposed_amount,
                "justification": payload.justification,
                "client_consent_acknowledged": payload.client_consent_acknowledged,
                "consent_reference": payload.consent_reference,
                "overridden_findings": [w.code for w in check.warnings],
                "overridden_at": now,
            },
            calculation_inputs=check.model_dump(mode="json"),
            status=AuditStatus.FAILED if rejected else AuditStatus.SUCCESS,
            commit=rejected,
        )
        return entry


__all__ = [
    "HardBlockError",
    "InstrumentNotFoundError",
    "NothingToOverrideError",
    "PortfolioClientMismatchError",
    "PortfolioNotFoundError",
    "SuitabilityEngine",
]
