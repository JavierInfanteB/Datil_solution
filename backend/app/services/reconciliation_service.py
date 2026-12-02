"""Position reconciliation (RF-02).

For every portfolio the settled BUY/SELL history is replayed chronologically (same quantity and
weighted-average-cost rules as ingestion) to obtain the *theoretical* position of each
instrument. It is compared with the stored live `positions` row and every discrepancy is
reported as an exception:

* QUANTITY_MISMATCH  stored quantity differs from the history                 (CRITICAL)
* MISSING_POSITION   history implies a holding but no position row exists     (CRITICAL)
* ORPHAN_POSITION    stored holding without any supporting transaction        (CRITICAL)
* NEGATIVE_BALANCE   history sells more than was bought                        (CRITICAL)
* COST_MISMATCH      same quantity but a different average cost               (WARNING)

Outcome per portfolio: settled transactions get `reconciliation_status` MATCHED / EXCEPTION, and a
single open `RECONCILIATION_EXCEPTION` alert is created, refreshed or resolved. The run is
idempotent and never modifies positions: correcting them is a deliberate, audited operator action.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Alert, Instrument, Portfolio, Position, Transaction
from app.models.enums import (
    AlertSeverity,
    AlertStatus,
    AlertType,
    AuditAction,
    PortfolioStatus,
    ReconciliationStatus,
    TransactionStatus,
    TransactionType,
)
from app.schemas.reconciliation import (
    ExceptionKind,
    ReconciliationException,
    ReconciliationRunResult,
)
from app.services import audit_service

logger = logging.getLogger(__name__)

QTY_Q = Decimal("0.000001")
# Average cost is order dependent and stored at 6 decimals; tolerate rounding noise only.
COST_TOLERANCE = Decimal("0.0001")
MAX_ALERT_LINES = 20
OPEN_STATES = (AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED)


class PortfolioNotFoundError(Exception):
    """The requested portfolio does not exist."""


def _q(value: Decimal) -> Decimal:
    return value.quantize(QTY_Q, rounding=ROUND_HALF_EVEN)


@dataclass
class ExpectedPosition:
    quantity: Decimal = Decimal(0)
    average_cost: Decimal = Decimal(0)
    went_negative: bool = False


def compute_expected_positions(
    trades: list[Transaction],
) -> dict[uuid.UUID, ExpectedPosition]:
    """Replay settled BUY/SELL transactions (any order in, applied chronologically)."""
    expected: dict[uuid.UUID, ExpectedPosition] = {}
    ordered = sorted(trades, key=lambda t: (t.trade_date, t.created_at, str(t.id)))
    for trade in ordered:
        if trade.instrument_id is None:
            continue
        state = expected.setdefault(trade.instrument_id, ExpectedPosition())
        if trade.transaction_type is TransactionType.BUY:
            new_quantity = state.quantity + trade.quantity
            if new_quantity > 0:
                state.average_cost = _q(
                    (max(state.quantity, Decimal(0)) * state.average_cost + trade.quantity * trade.price)
                    / (max(state.quantity, Decimal(0)) + trade.quantity)
                )
            state.quantity = new_quantity
        else:  # SELL
            state.quantity -= trade.quantity
            if state.quantity < 0:
                state.went_negative = True
            if state.quantity == 0:
                state.average_cost = Decimal(0)
    return expected


def compare(
    portfolio_id: uuid.UUID,
    expected: dict[uuid.UUID, ExpectedPosition],
    stored: dict[uuid.UUID, Position],
    tickers: dict[uuid.UUID, str],
) -> tuple[list[ReconciliationException], int, int]:
    """Return (exceptions, positions_checked, matched_positions)."""
    exceptions: list[ReconciliationException] = []
    checked = matched = 0

    def add(
        instrument_id: uuid.UUID,
        kind: ExceptionKind,
        severity: AlertSeverity,
        exp: ExpectedPosition | None,
        pos: Position | None,
        message: str,
    ) -> None:
        exceptions.append(
            ReconciliationException(
                portfolio_id=portfolio_id,
                instrument_id=instrument_id,
                ticker=tickers.get(instrument_id, "?"),
                kind=kind,
                severity=severity,
                expected_quantity=exp.quantity if exp else Decimal(0),
                stored_quantity=pos.quantity if pos else Decimal(0),
                expected_average_cost=exp.average_cost if exp else Decimal(0),
                stored_average_cost=pos.average_cost_price if pos else Decimal(0),
                message=message,
            )
        )

    for instrument_id in sorted(expected.keys() | stored.keys(), key=str):
        exp, pos = expected.get(instrument_id), stored.get(instrument_id)
        ticker = tickers.get(instrument_id, "?")

        if exp is None:
            assert pos is not None
            if pos.quantity == 0:
                continue  # empty row without history: nothing to reconcile
            checked += 1
            add(instrument_id, ExceptionKind.ORPHAN_POSITION, AlertSeverity.CRITICAL, None, pos,
                f"{ticker}: stored quantity {pos.quantity} has no supporting transactions")
            continue

        checked += 1
        if exp.went_negative:
            add(instrument_id, ExceptionKind.NEGATIVE_BALANCE, AlertSeverity.CRITICAL, exp, pos,
                f"{ticker}: transaction history sells more than was bought")
        elif pos is None:
            if exp.quantity != 0:
                add(instrument_id, ExceptionKind.MISSING_POSITION, AlertSeverity.CRITICAL, exp, None,
                    f"{ticker}: history implies quantity {exp.quantity} but no position is stored")
            else:
                matched += 1
        elif pos.quantity != exp.quantity:
            add(instrument_id, ExceptionKind.QUANTITY_MISMATCH, AlertSeverity.CRITICAL, exp, pos,
                f"{ticker}: stored quantity {pos.quantity} differs from history {exp.quantity}")
        elif exp.quantity > 0 and abs(pos.average_cost_price - exp.average_cost) > COST_TOLERANCE:
            add(instrument_id, ExceptionKind.COST_MISMATCH, AlertSeverity.WARNING, exp, pos,
                f"{ticker}: stored average cost {pos.average_cost_price} differs from history {exp.average_cost}")
        else:
            matched += 1
    return exceptions, checked, matched


class ReconciliationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def run(
        self,
        portfolio_id: uuid.UUID | None,
        *,
        actor_id: uuid.UUID,
        actor_role: str,
        request: Request | None = None,
    ) -> ReconciliationRunResult:
        session = self.session
        stmt = select(Portfolio).where(Portfolio.status != PortfolioStatus.CLOSED).order_by(Portfolio.portfolio_code)
        if portfolio_id is not None:
            stmt = select(Portfolio).where(Portfolio.id == portfolio_id)
        portfolios = list((await session.scalars(stmt)).all())
        if portfolio_id is not None and not portfolios:
            raise PortfolioNotFoundError

        totals = dict(positions=0, matched=0, txn_matched=0, txn_flagged=0, created=0, updated=0, resolved=0)
        all_exceptions: list[ReconciliationException] = []

        for portfolio in portfolios:
            exceptions = await self._reconcile_portfolio(portfolio, totals)
            all_exceptions.extend(exceptions)

        result = ReconciliationRunResult(
            portfolios_checked=len(portfolios),
            positions_checked=totals["positions"],
            matched_positions=totals["matched"],
            exception_count=len(all_exceptions),
            transactions_matched=totals["txn_matched"],
            transactions_flagged=totals["txn_flagged"],
            alerts_created=totals["created"],
            alerts_updated=totals["updated"],
            alerts_resolved=totals["resolved"],
            exceptions=all_exceptions,
        )

        await audit_service.record(
            session,
            action=AuditAction.UPDATE,
            entity_name="Reconciliation",
            entity_id=portfolio_id,
            actor_id=actor_id,
            actor_role=actor_role,
            request=request,
            after=result.model_dump(mode="json", exclude={"exceptions"}),
            calculation_inputs={"portfolio_id": portfolio_id, "scope": "PORTFOLIO" if portfolio_id else "ALL"},
        )
        await session.commit()
        logger.info(
            "Reconciliation run finished",
            extra={"portfolios": len(portfolios), "exceptions": len(all_exceptions)},
        )
        return result

    async def _reconcile_portfolio(self, portfolio: Portfolio, totals: dict[str, int]) -> list[ReconciliationException]:
        session = self.session
        trades = list(
            (
                await session.scalars(
                    select(Transaction).where(
                        Transaction.portfolio_id == portfolio.id,
                        Transaction.status == TransactionStatus.SETTLED,
                        Transaction.transaction_type.in_([TransactionType.BUY, TransactionType.SELL]),
                    )
                )
            ).all()
        )
        stored = {p.instrument_id: p for p in await session.scalars(select(Position).where(Position.portfolio_id == portfolio.id))}
        instrument_ids = list({t.instrument_id for t in trades if t.instrument_id} | stored.keys())
        tickers: dict[uuid.UUID, str] = {}
        if instrument_ids:
            tickers = {
                i.id: i.ticker for i in await session.scalars(select(Instrument).where(Instrument.id.in_(instrument_ids)))
            }

        expected = compute_expected_positions(trades)
        exceptions, checked, matched = compare(portfolio.id, expected, stored, tickers)
        totals["positions"] += checked
        totals["matched"] += matched

        flagged = list({e.instrument_id for e in exceptions})
        base = (Transaction.portfolio_id == portfolio.id, Transaction.status == TransactionStatus.SETTLED)
        if flagged:
            res = await session.execute(
                update(Transaction)
                .where(*base, Transaction.instrument_id.in_(flagged), Transaction.reconciliation_status != ReconciliationStatus.EXCEPTION)
                .values(reconciliation_status=ReconciliationStatus.EXCEPTION)
            )
            totals["txn_flagged"] += res.rowcount or 0
            clean = Transaction.instrument_id.is_(None) | Transaction.instrument_id.not_in(flagged)
        else:
            clean = Transaction.id.is_not(None)
        res = await session.execute(
            update(Transaction)
            .where(*base, clean, Transaction.reconciliation_status != ReconciliationStatus.MATCHED)
            .values(reconciliation_status=ReconciliationStatus.MATCHED)
        )
        totals["txn_matched"] += res.rowcount or 0

        await self._sync_alert(portfolio, exceptions, totals)
        return exceptions

    async def _sync_alert(self, portfolio: Portfolio, exceptions: list[ReconciliationException], totals: dict[str, int]) -> None:
        """Keep exactly one open alert per portfolio: create, refresh or resolve it."""
        session = self.session
        open_alert = await session.scalar(
            select(Alert)
            .where(
                Alert.portfolio_id == portfolio.id,
                Alert.alert_type == AlertType.RECONCILIATION_EXCEPTION,
                Alert.status.in_(OPEN_STATES),
            )
            .order_by(Alert.created_at.desc())
            .limit(1)
        )

        if not exceptions:
            if open_alert is not None:
                open_alert.status = AlertStatus.RESOLVED
                open_alert.resolved_at = datetime.now(UTC)
                open_alert.resolution_notes = "Resolved automatically: reconciliation found no discrepancies"
                totals["resolved"] += 1
            return

        severity = (
            AlertSeverity.CRITICAL
            if any(e.severity is AlertSeverity.CRITICAL for e in exceptions)
            else AlertSeverity.WARNING
        )
        title = f"Reconciliation exceptions in portfolio {portfolio.portfolio_code}: {len(exceptions)}"[:255]
        lines = [f"[{e.kind.value}] {e.message}" for e in exceptions[:MAX_ALERT_LINES]]
        if len(exceptions) > MAX_ALERT_LINES:
            lines.append(f"... and {len(exceptions) - MAX_ALERT_LINES} more")
        description = "\n".join(lines)

        if open_alert is None:
            session.add(
                Alert(
                    portfolio_id=portfolio.id,
                    alert_type=AlertType.RECONCILIATION_EXCEPTION,
                    severity=severity,
                    title=title,
                    description=description,
                )
            )
            totals["created"] += 1
        else:
            open_alert.severity = severity
            open_alert.title = title
            open_alert.description = description
            totals["updated"] += 1
