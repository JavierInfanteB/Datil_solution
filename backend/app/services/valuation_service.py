"""Valuation runs and snapshot retrieval (RF-03, RF-09).

A run marks the portfolio to market at a cut-off date, computes the return metrics and persists an
immutable snapshot (`valuation_snapshots` + `valuation_positions`) stamped with the methodology
version. Snapshots are never overwritten: a second run for the same portfolio, cut-off date and
methodology version is rejected, so every figure that was reported can be reproduced and audited.
Each run (successful or not) appends a `VALUATION_RUN` audit event holding the calculation inputs.
"""

import logging
import uuid
from datetime import UTC, date, datetime

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Instrument, Portfolio, ValuationPosition, ValuationSnapshot
from app.models.enums import AuditAction, AuditStatus
from app.schemas.valuation import (
    PositionValuationRead,
    ValuationPositionsRead,
    ValuationSummaryRead,
)
from app.services import audit_service
from app.services.finance_math import METHODOLOGY_VERSION, Q4, ValuationDataError, quantize
from app.services.performance_service import snapshot_returns
from app.services.valuation_engine import PortfolioValue, load_ledger, realized_pnl, value_portfolio

logger = logging.getLogger(__name__)


class PortfolioNotFoundError(Exception):
    """The requested portfolio does not exist."""


class SnapshotExistsError(Exception):
    """An immutable snapshot already exists for this portfolio, cut-off date and methodology."""


class SnapshotNotFoundError(Exception):
    """No valuation snapshot is available for the requested portfolio/date."""


class ValuationFailedError(Exception):
    """Market data or history was insufficient to value the portfolio. Carries a safe message."""


def _inputs_snapshot(portfolio: Portfolio, valued: PortfolioValue, tickers: dict[uuid.UUID, str]) -> dict:
    """Exact prices, FX rates, quantities and cash used by the run (reproducibility, RF-03)."""
    return {
        "portfolio_id": portfolio.id,
        "base_currency": portfolio.base_currency,
        "cut_off_date": valued.as_of,
        "methodology_version": METHODOLOGY_VERSION,
        "positions": [
            {
                "instrument_id": p.instrument_id,
                "ticker": tickers.get(p.instrument_id),
                "quantity": p.quantity,
                "market_price": p.market_price,
                "price_date": p.price_date,
                "price_currency": p.price_currency,
                "fx_rate": p.fx_rate,
                "accrued_interest": p.accrued_interest,
            }
            for p in valued.positions
        ],
        "cash_by_currency": valued.cash_by_currency,
        "fx_rates": valued.fx_rates,
    }


class ValuationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _portfolio(self, portfolio_id: uuid.UUID) -> Portfolio:
        portfolio = await self.session.get(Portfolio, portfolio_id)
        if portfolio is None:
            raise PortfolioNotFoundError
        return portfolio

    async def run(
        self,
        portfolio_id: uuid.UUID,
        cut_off_date: date,
        *,
        actor_id: uuid.UUID,
        actor_role: str,
        request: Request | None = None,
    ) -> ValuationSummaryRead:
        session = self.session
        portfolio = await self._portfolio(portfolio_id)
        base_audit = dict(
            action=AuditAction.VALUATION_RUN,
            entity_name="ValuationSnapshot",
            actor_id=actor_id,
            actor_role=actor_role,
            request=request,
        )

        exists = await session.scalar(
            select(ValuationSnapshot.id).where(
                ValuationSnapshot.portfolio_id == portfolio.id,
                ValuationSnapshot.cut_off_date == cut_off_date,
                ValuationSnapshot.methodology_version == METHODOLOGY_VERSION,
            )
        )
        if exists is not None:
            await self._audit_failure(base_audit, portfolio_id, cut_off_date, "snapshot_exists")
            raise SnapshotExistsError

        try:
            ledger = await load_ledger(session, portfolio, cut_off_date)
            valued = value_portfolio(ledger, cut_off_date)
            realized_ytd = realized_pnl(ledger, date(cut_off_date.year - 1, 12, 31), cut_off_date)
            returns = snapshot_returns(ledger, cut_off_date)
        except ValuationDataError as exc:
            logger.warning("Valuation failed", extra={"portfolio_id": str(portfolio.id), "reason": str(exc)})
            await self._audit_failure(base_audit, portfolio_id, cut_off_date, "insufficient_data", str(exc))
            raise ValuationFailedError(str(exc)) from None

        snapshot = ValuationSnapshot(
            portfolio_id=portfolio.id,
            cut_off_date=cut_off_date,
            total_asset_value=valued.total_asset_value,
            cash_balance=valued.cash_balance,
            total_portfolio_value=valued.total_value,
            total_cost_basis=valued.total_cost_basis,
            unrealized_pnl=valued.unrealized_pnl,
            realized_pnl_ytd=quantize(realized_ytd, Q4),
            twr_mtd=returns.get("twr_mtd"),
            twr_ytd=returns.get("twr_ytd"),
            twr_1y=returns.get("twr_1y"),
            twr_inception=returns.get("twr_inception"),
            mwr_xirr=returns.get("mwr_xirr"),
            methodology_version=METHODOLOGY_VERSION,
            calculated_at=datetime.now(UTC),
        )
        session.add(snapshot)
        try:
            await session.flush()
        except IntegrityError:
            await session.rollback()  # expires ORM objects: only plain values are used below
            await self._audit_failure(base_audit, portfolio_id, cut_off_date, "snapshot_exists")
            raise SnapshotExistsError from None

        session.add_all(
            ValuationPosition(
                snapshot_id=snapshot.id,
                instrument_id=p.instrument_id,
                quantity=p.quantity,
                market_price=p.market_price,
                fx_rate=p.fx_rate,
                accrued_interest=p.accrued_interest,
                market_value=p.market_value,
                cost_basis=p.cost_basis,
                unrealized_pnl=p.unrealized_pnl,
                weight_pct=p.weight_pct,
            )
            for p in valued.positions
        )
        summary = ValuationSummaryRead.from_snapshot(snapshot, portfolio.base_currency)
        tickers = {iid: i.ticker for iid, i in ledger.instruments.items()}
        await audit_service.record(
            session,
            entity_id=snapshot.id,
            after=summary.model_dump(mode="json"),
            calculation_inputs=_inputs_snapshot(portfolio, valued, tickers),
            **base_audit,
        )
        await session.commit()
        logger.info(
            "Valuation run completed",
            extra={"portfolio_id": str(portfolio.id), "positions": len(valued.positions)},
        )
        return summary

    async def _audit_failure(
        self, base_audit: dict, portfolio_id: uuid.UUID, cut_off: date, reason: str, detail: str | None = None
    ) -> None:
        await audit_service.record(
            self.session,
            entity_id=portfolio_id,
            calculation_inputs={
                "portfolio_id": portfolio_id,
                "cut_off_date": cut_off,
                "methodology_version": METHODOLOGY_VERSION,
                "reason": reason,
                "detail": detail,
            },
            status=AuditStatus.FAILED,
            commit=True,
            **base_audit,
        )

    # ------------------------------------------------------------------------- reads

    async def _find_snapshot(
        self, portfolio_id: uuid.UUID, as_of: date | None
    ) -> tuple[Portfolio, ValuationSnapshot]:
        portfolio = await self._portfolio(portfolio_id)
        stmt = select(ValuationSnapshot).where(ValuationSnapshot.portfolio_id == portfolio_id)
        if as_of is not None:
            stmt = stmt.where(ValuationSnapshot.cut_off_date <= as_of)
        stmt = stmt.order_by(
            ValuationSnapshot.cut_off_date.desc(), ValuationSnapshot.calculated_at.desc()
        ).limit(1)
        snapshot = await self.session.scalar(stmt)
        if snapshot is None:
            raise SnapshotNotFoundError
        return portfolio, snapshot

    async def summary(self, portfolio_id: uuid.UUID, as_of: date | None = None) -> ValuationSummaryRead:
        """Latest snapshot at or before `as_of` (latest overall when omitted)."""
        portfolio, snapshot = await self._find_snapshot(portfolio_id, as_of)
        return ValuationSummaryRead.from_snapshot(snapshot, portfolio.base_currency)

    async def positions(self, portfolio_id: uuid.UUID, as_of: date | None = None) -> ValuationPositionsRead:
        portfolio, snapshot = await self._find_snapshot(portfolio_id, as_of)
        rows = (
            await self.session.execute(
                select(ValuationPosition, Instrument)
                .join(Instrument, Instrument.id == ValuationPosition.instrument_id)
                .where(ValuationPosition.snapshot_id == snapshot.id)
                .order_by(ValuationPosition.market_value.desc(), Instrument.ticker)
            )
        ).all()
        return ValuationPositionsRead(
            snapshot_id=snapshot.id,
            portfolio_id=portfolio.id,
            cut_off_date=snapshot.cut_off_date,
            base_currency=portfolio.base_currency,
            cash_balance=snapshot.cash_balance,
            total_portfolio_value=snapshot.total_portfolio_value,
            methodology_version=snapshot.methodology_version,
            positions=[
                PositionValuationRead(
                    instrument_id=instrument.id,
                    ticker=instrument.ticker,
                    name=instrument.name,
                    asset_class=instrument.asset_class,
                    currency=instrument.currency,
                    quantity=vp.quantity,
                    market_price=vp.market_price,
                    fx_rate=vp.fx_rate,
                    accrued_interest=vp.accrued_interest,
                    market_value=vp.market_value,
                    cost_basis=vp.cost_basis,
                    unrealized_pnl=vp.unrealized_pnl,
                    weight_pct=vp.weight_pct,
                )
                for vp, instrument in rows
            ],
        )


__all__ = [
    "PortfolioNotFoundError",
    "SnapshotExistsError",
    "SnapshotNotFoundError",
    "ValuationFailedError",
    "ValuationService",
]
