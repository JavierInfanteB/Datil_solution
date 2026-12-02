"""Concentration, drawdown, maturity and profile-expiry monitoring with alert generation (RF-07, RF-11).

`evaluate` reads the latest valuation snapshot of a portfolio (it never revalues), checks it against
the limits in force (Section 4.4) and reconciles the `alerts` table:

- a breach with no active alert creates one;
- a breach that already has an OPEN/ACKNOWLEDGED alert refreshes that alert (no duplicates);
- a breach whose alert was OVERRIDDEN within the last `OVERRIDE_GRACE_DAYS` days is not re-raised;
- an active alert whose condition no longer holds is auto-resolved.

Alerts owned by this service carry the `ALERT_PREFIX` title prefix, which together with the alert
type is the deduplication key. Suitability and reconciliation alerts are never touched.

Drawdown is measured on total portfolio value exactly as specified in Section 4.4; external cash
flows (deposits / withdrawals) are not stripped out, so a large withdrawal registers as drawdown.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Alert, Client, Portfolio, ValuationSnapshot
from app.models.enums import AlertSeverity, AlertStatus, AlertType, AuditAction
from app.schemas.alerts import ACTIVE_STATUSES, AlertRead
from app.schemas.risk import (
    DrawdownCheck,
    LimitCheck,
    LimitStatus,
    MaturityItem,
    RiskEvaluationResult,
)
from app.services import audit_service
from app.services.finance_math import Q4, quantize
from app.services.risk_exposure import (
    EffectiveLimits,
    Holding,
    compute_exposures,
    latest_snapshot,
    load_holdings,
    load_portfolio_context,
    resolve_limits,
)
from app.services.risk_service import (
    PROFILE_EXPIRY_NOTICE_DAYS,
    RiskProfilingService,
    days_to_expiry,
    is_expired,
    load_profile_limits,
)

logger = logging.getLogger(__name__)

ALERT_PREFIX = "[RISK] "
MATURITY_MILESTONES = (30, 15, 3)  # days before maturity (Section 4.4)
OVERRIDE_GRACE_DAYS = 30
MANAGED_TYPES = (
    AlertType.CONCENTRATION_LIMIT,
    AlertType.DRAWDOWN_THRESHOLD,
    AlertType.EXPIRATION_MATURITY,
    AlertType.PROFILE_EXPIRING,
)
TITLE_MAX = 255
HUNDRED = Decimal(100)


class PortfolioNotFoundError(Exception):
    """The portfolio does not exist."""


class NoSnapshotError(Exception):
    """The portfolio has no valuation snapshot to evaluate."""


@dataclass(frozen=True)
class DesiredAlert:
    alert_type: AlertType
    severity: AlertSeverity
    title: str
    description: str

    @property
    def key(self) -> tuple[AlertType, str]:
        return self.alert_type, self.title


def _title(text: str) -> str:
    return (ALERT_PREFIX + text)[:TITLE_MAX]


def milestone_for(days: int) -> int | None:
    """Smallest notice milestone (30/15/3) that `days` to maturity has reached, else None."""
    reached = [m for m in MATURITY_MILESTONES if days <= m]
    return min(reached) if reached else None


# --------------------------------------------------------------------- pure evaluation


def evaluate_limits(
    holdings: list[Holding], total_value: Decimal, base_currency: str, limits: EffectiveLimits
) -> list[LimitCheck]:
    exposures = compute_exposures(holdings, total_value, base_currency)

    def check(rule: str, actual: Decimal, limit: Decimal, subject: str | None = None) -> LimitCheck:
        return LimitCheck(
            rule=rule,
            subject=subject,
            limit_pct=limit,
            actual_pct=actual,
            status=LimitStatus.BREACH if actual > limit else LimitStatus.OK,
        )

    out = [check("ISSUER", v, limits.issuer_pct, k) for k, v in sorted(exposures.issuer.items())]
    out += [check("SECTOR", v, limits.sector_pct, k) for k, v in sorted(exposures.sector.items())]
    out += [
        check("FOREIGN_CURRENCY", exposures.foreign_currency, limits.foreign_currency_pct),
        check("EQUITY", exposures.equity, limits.equity_pct),
        check("DERIVATIVE", exposures.derivative, limits.derivative_pct),
        check("ILLIQUID", exposures.illiquid, limits.illiquid_pct),
    ]
    return out


def evaluate_drawdown(
    peak_value: Decimal,
    peak_date: date,
    current_value: Decimal,
    current_date: date,
    threshold_pct: Decimal,
) -> DrawdownCheck:
    drawdown = quantize((current_value - peak_value) / peak_value * HUNDRED, Q4) if peak_value > 0 else Decimal(0)
    return DrawdownCheck(
        peak_value=peak_value,
        peak_date=peak_date,
        current_value=current_value,
        current_date=current_date,
        drawdown_pct=drawdown,
        threshold_pct=threshold_pct,
        status=LimitStatus.BREACH if drawdown <= threshold_pct else LimitStatus.OK,
    )


def evaluate_maturities(holdings: list[Holding], today: date) -> list[MaturityItem]:
    items = []
    for h in holdings:
        if h.maturity_date is None:
            continue
        days = (h.maturity_date - today).days
        if 0 <= days <= max(MATURITY_MILESTONES):
            items.append(
                MaturityItem(
                    instrument_id=h.instrument_id,
                    ticker=h.ticker,
                    maturity_date=h.maturity_date,
                    days_to_maturity=days,
                    market_value=h.market_value,
                    milestone_days=milestone_for(days),
                )
            )
    return sorted(items, key=lambda i: (i.days_to_maturity, i.ticker))


def desired_alerts(
    limit_checks: list[LimitCheck],
    drawdown: DrawdownCheck | None,
    maturities: list[MaturityItem],
) -> tuple[list[DesiredAlert], set[tuple[AlertType, str]]]:
    """Alerts the current state calls for, plus extra keys that must stay open (earlier notices)."""
    desired: list[DesiredAlert] = []
    keep: set[tuple[AlertType, str]] = set()

    for c in limit_checks:
        if c.status is not LimitStatus.BREACH:
            continue
        scope = f"{c.rule} - {c.subject}" if c.subject else c.rule
        desired.append(
            DesiredAlert(
                AlertType.CONCENTRATION_LIMIT,
                AlertSeverity.WARNING,
                _title(f"Concentration limit: {scope}"),
                f"{scope} exposure is {c.actual_pct}% of the portfolio, above the {c.limit_pct}% limit "
                f"(excess {c.actual_pct - c.limit_pct}%).",
            )
        )

    if drawdown is not None and drawdown.status is LimitStatus.BREACH:
        desired.append(
            DesiredAlert(
                AlertType.DRAWDOWN_THRESHOLD,
                AlertSeverity.CRITICAL,
                _title("Drawdown threshold breached"),
                f"Portfolio value {drawdown.current_value} on {drawdown.current_date} is "
                f"{drawdown.drawdown_pct}% from its peak of {drawdown.peak_value} on {drawdown.peak_date} "
                f"(threshold {drawdown.threshold_pct}%).",
            )
        )

    for m in maturities:
        if m.milestone_days is None:
            continue
        for notice in MATURITY_MILESTONES:
            if notice < m.milestone_days:
                continue
            title = _title(f"Maturity in {notice} days: {m.ticker}")
            if notice == m.milestone_days:
                desired.append(
                    DesiredAlert(
                        AlertType.EXPIRATION_MATURITY,
                        AlertSeverity.INFO,
                        title,
                        f"{m.ticker} matures on {m.maturity_date} ({m.days_to_maturity} days). "
                        f"Position value {m.market_value}.",
                    )
                )
            else:
                keep.add((AlertType.EXPIRATION_MATURITY, title))  # earlier notice stays until maturity
    return desired, keep


# ---------------------------------------------------------------------------- service


class RiskMonitoringService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def evaluate(
        self,
        portfolio_id: uuid.UUID,
        as_of: date | None = None,
        *,
        actor_id: uuid.UUID | None = None,
        actor_role: str | None = None,
        request: Request | None = None,
    ) -> RiskEvaluationResult:
        context = await load_portfolio_context(self.session, portfolio_id)
        if context is None:
            raise PortfolioNotFoundError
        portfolio, client = context

        # Serialise concurrent evaluations of the same portfolio so alerts are not duplicated.
        await self.session.execute(select(Portfolio.id).where(Portfolio.id == portfolio_id).with_for_update())

        snapshot = await latest_snapshot(self.session, portfolio_id, as_of)
        if snapshot is None:
            raise NoSnapshotError

        now = datetime.now(UTC)
        today = as_of or now.date()
        holdings = await load_holdings(self.session, snapshot.id)
        profile = await RiskProfilingService(self.session).latest(client.id)
        profile_limits = (
            await load_profile_limits(self.session, profile.profile_category) if profile is not None else None
        )
        limits = await resolve_limits(self.session, portfolio.id, client.segment, profile_limits)

        limit_checks = evaluate_limits(holdings, snapshot.total_portfolio_value, portfolio.base_currency, limits)
        drawdown = await self._drawdown(snapshot, limits.drawdown_pct)
        maturities = evaluate_maturities(holdings, today)

        desired, keep = desired_alerts(limit_checks, drawdown, maturities)
        desired += self._profile_alerts(client, profile, now)

        created, updated, closed = await self._reconcile(portfolio.id, desired, keep, now)

        breaches = sum(1 for c in limit_checks if c.status is LimitStatus.BREACH)
        breaches += 1 if drawdown is not None and drawdown.status is LimitStatus.BREACH else 0

        result = RiskEvaluationResult(
            portfolio_id=portfolio.id,
            as_of=snapshot.cut_off_date,
            snapshot_id=snapshot.id,
            total_portfolio_value=snapshot.total_portfolio_value,
            base_currency=portfolio.base_currency,
            profile_category=profile.profile_category if profile is not None else None,
            limits=limit_checks,
            drawdown=drawdown,
            maturities=maturities,
            breaches=breaches,
            alerts_created=[AlertRead.model_validate(a) for a in created],
            alerts_updated=[AlertRead.model_validate(a) for a in updated],
            alerts_closed=closed,
        )
        await audit_service.record(
            self.session,
            action=AuditAction.CREATE,
            entity_name="RiskEvaluation",
            entity_id=portfolio.id,
            actor_id=actor_id,
            actor_role=actor_role,
            request=request,
            after={
                "snapshot_id": snapshot.id,
                "cut_off_date": snapshot.cut_off_date,
                "breaches": breaches,
                "alerts_created": [a.id for a in created],
                "alerts_updated": [a.id for a in updated],
                "alerts_closed": closed,
            },
            calculation_inputs={
                "limits": limits.__dict__,
                "total_portfolio_value": snapshot.total_portfolio_value,
                "evaluated_on": today,
            },
        )
        await self.session.commit()
        logger.info(
            "Risk evaluation completed",
            extra={
                "portfolio_id": str(portfolio.id),
                "breaches": breaches,
                "alerts_created": len(created),
                "closed": closed,
            },
        )
        return result

    async def _drawdown(self, snapshot: ValuationSnapshot, threshold: Decimal) -> DrawdownCheck | None:
        peak = (
            await self.session.execute(
                select(ValuationSnapshot.total_portfolio_value, ValuationSnapshot.cut_off_date)
                .where(
                    ValuationSnapshot.portfolio_id == snapshot.portfolio_id,
                    ValuationSnapshot.cut_off_date <= snapshot.cut_off_date,
                )
                .order_by(ValuationSnapshot.total_portfolio_value.desc(), ValuationSnapshot.cut_off_date)
                .limit(1)
            )
        ).first()
        if peak is None or peak[0] <= 0:
            return None
        return evaluate_drawdown(peak[0], peak[1], snapshot.total_portfolio_value, snapshot.cut_off_date, threshold)

    @staticmethod
    def _profile_alerts(client: Client, profile, now: datetime) -> list[DesiredAlert]:
        """Annual review (Section 4.3): notice within 30 days of expiry, escalated once expired."""
        if profile is None:
            return []
        days = days_to_expiry(profile, now)
        expired = is_expired(profile, now)
        if not expired and (days is None or days > PROFILE_EXPIRY_NOTICE_DAYS):
            return []
        detail = (
            "has expired"
            if expired
            else f"expires in {days} days"
        )
        return [
            DesiredAlert(
                AlertType.PROFILE_EXPIRING,
                AlertSeverity.WARNING,
                _title(f"Risk profile review required: {client.client_code}"),
                f"The risk profile of client {client.client_code} {detail}"
                f" (expires_at: {profile.expires_at}). A new questionnaire is required.",
            )
        ]

    async def _reconcile(
        self,
        portfolio_id: uuid.UUID,
        desired: list[DesiredAlert],
        keep: set[tuple[AlertType, str]],
        now: datetime,
    ) -> tuple[list[Alert], list[Alert], int]:
        existing = list(
            await self.session.scalars(
                select(Alert).where(
                    Alert.portfolio_id == portfolio_id,
                    Alert.alert_type.in_(MANAGED_TYPES),
                    Alert.title.startswith(ALERT_PREFIX),
                    Alert.status.in_((*ACTIVE_STATUSES, AlertStatus.OVERRIDDEN)),
                )
            )
        )
        grace_start = now - timedelta(days=OVERRIDE_GRACE_DAYS)
        active = {(a.alert_type, a.title): a for a in existing if a.status in ACTIVE_STATUSES}
        suppressed = {
            (a.alert_type, a.title)
            for a in existing
            if a.status is AlertStatus.OVERRIDDEN and a.resolved_at is not None and a.resolved_at >= grace_start
        }

        created: list[Alert] = []
        updated: list[Alert] = []
        for d in desired:
            current = active.get(d.key)
            if current is not None:
                if current.description != d.description or current.severity != d.severity:
                    current.description = d.description
                    current.severity = d.severity
                    updated.append(current)
            elif d.key not in suppressed:
                alert = Alert(
                    portfolio_id=portfolio_id,
                    alert_type=d.alert_type,
                    severity=d.severity,
                    title=d.title,
                    description=d.description,
                    status=AlertStatus.OPEN,
                    resolution_notes=None,
                    resolved_by=None,
                    created_at=now,
                    resolved_at=None,
                )
                self.session.add(alert)
                created.append(alert)

        wanted = {d.key for d in desired} | keep
        closed = 0
        for key, alert in active.items():
            if key not in wanted:
                alert.status = AlertStatus.RESOLVED
                alert.resolution_notes = "Auto-resolved: the monitored condition no longer holds."
                alert.resolved_by = None
                alert.resolved_at = now
                closed += 1

        await self.session.flush()
        return created, updated, closed


__all__ = [
    "ALERT_PREFIX",
    "NoSnapshotError",
    "PortfolioNotFoundError",
    "RiskMonitoringService",
    "evaluate_drawdown",
    "evaluate_limits",
    "evaluate_maturities",
    "milestone_for",
]
