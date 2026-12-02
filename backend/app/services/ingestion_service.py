"""Batch ingestion of transactions, market prices and FX rates (RF-02).

Processing model
----------------
1. The raw payload is hashed (SHA-256). A payload already PROCESSED for the same batch type
   is rejected (`DuplicateBatchError`), which makes re-uploading a file idempotent.
2. The payload is parsed (CSV: delimiter detection, header validation; JSON: array of rows)
   and every row is validated independently so all problems are reported at once.
3. Semantic checks run against the database (portfolio / instrument / currency exist and are
   active, currencies are aligned) and rows identical to existing records are counted as
   duplicates and skipped instead of being inserted twice.
4. For settled BUY/SELL transactions the resulting positions are simulated in memory
   (quantity and weighted average cost, no short selling).
5. The batch is all-or-nothing: if any row is rejected nothing is written except the batch
   record (status FAILED) and its audit event. Otherwise transactions, positions, the batch
   record and the `BATCH_INGEST` audit event are committed in a single database transaction.

Position quantities are order-independent sums, but the average cost depends on the order in
which trades are applied: trades are applied chronologically within a batch and batches in
arrival order.
"""

import csv
import hashlib
import io
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from fastapi import Request
from pydantic import BaseModel, ValidationError
from sqlalchemy import select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Currency,
    ExchangeRate,
    IngestionBatch,
    Instrument,
    MarketPrice,
    Portfolio,
    Position,
    Transaction,
)
from app.models.enums import (
    AuditAction,
    AuditStatus,
    IngestionBatchType,
    IngestionFormat,
    IngestionStatus,
    PortfolioStatus,
    TransactionStatus,
    TransactionType,
)
from app.schemas.ingestion import (
    MAX_BATCH_ROWS,
    TRADE_TYPES,
    ExchangeRateRow,
    MarketPriceRow,
    TransactionRow,
)
from app.services import audit_service

logger = logging.getLogger(__name__)

# Upper bound of persisted row errors per batch (the true rejected count is always stored).
MAX_RECORDED_ERRORS = 500
MAX_MESSAGE_LENGTH = 300

QTY_Q = Decimal("0.000001")
AMT_Q = Decimal("0.0001")
MAX_AMOUNT = Decimal(10) ** 14  # NUMERIC(18, 4)

ROW_MODELS: dict[IngestionBatchType, type[BaseModel]] = {
    IngestionBatchType.TRANSACTIONS: TransactionRow,
    IngestionBatchType.MARKET_PRICES: MarketPriceRow,
    IngestionBatchType.EXCHANGE_RATES: ExchangeRateRow,
}


class IngestionError(Exception):
    """Base class for ingestion failures that map to a client error."""


class DuplicateBatchError(IngestionError):
    """The same payload was already processed successfully."""

    def __init__(self, batch_id: uuid.UUID) -> None:
        super().__init__("Batch already processed")
        self.batch_id = batch_id


# --------------------------------------------------------------------------- parsing


def _err(row: int, field_name: str | None, message: str) -> dict[str, Any]:
    return {"row": row, "field": field_name, "message": message[:MAX_MESSAGE_LENGTH]}


@dataclass
class RawRow:
    number: int
    values: dict[str, Any]


@dataclass
class ParseResult:
    rows: list[RawRow] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)
    total: int = 0  # data rows seen, including rows rejected while parsing


def _detect_delimiter(header_line: str) -> str:
    counts = {d: header_line.count(d) for d in ",;\t|"}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] else ","


def _check_header(header: list[str], model: type[BaseModel], line: int) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    allowed = set(model.model_fields)
    for name in sorted({h for h in header if header.count(h) > 1}):
        errors.append(_err(line, name, f"Duplicate column '{name}'"))
    for name in header:
        if name not in allowed:
            errors.append(_err(line, name, f"Unknown column '{name}'"))
    for name, info in model.model_fields.items():
        if info.is_required() and name not in header:
            errors.append(_err(line, name, f"Missing required column '{name}'"))
    return errors


def parse_csv(raw: bytes, model: type[BaseModel]) -> ParseResult:
    """Parse CSV: UTF-8 (BOM tolerated), delimiter among `, ; TAB |`, case-insensitive header."""
    result = ParseResult()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        result.errors.append(_err(0, None, "File must be UTF-8 encoded"))
        return result

    first_line = next((line for line in text.splitlines() if line.strip()), None)
    if first_line is None:
        result.errors.append(_err(0, None, "File is empty"))
        return result

    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_detect_delimiter(first_line))
    header: list[str] | None = None
    try:
        for cells in reader:
            if not any(cell.strip() for cell in cells):
                continue  # blank line
            if header is None:
                header = [cell.strip().lower() for cell in cells]
                header_errors = _check_header(header, model, reader.line_num)
                if header_errors:
                    result.errors.extend(header_errors)
                    return result
                continue
            if result.total >= MAX_BATCH_ROWS:
                result.errors.append(_err(0, None, f"Batch exceeds {MAX_BATCH_ROWS} rows"))
                return result
            result.total += 1
            if len(cells) != len(header):
                result.errors.append(
                    _err(reader.line_num, None, f"Expected {len(header)} columns, found {len(cells)}")
                )
                continue
            values = {name: cell.strip() for name, cell in zip(header, cells) if cell.strip() != ""}
            result.rows.append(RawRow(reader.line_num, values))
    except csv.Error:
        result.errors.append(_err(reader.line_num, None, "Malformed CSV content"))
        return result

    if header is None or result.total == 0:
        result.errors.append(_err(0, None, "File contains no data rows"))
    return result


def _reject_constant(_: str) -> Any:
    raise ValueError("Non-finite numbers are not allowed")


def parse_json(raw: bytes) -> ParseResult:
    """Parse JSON: an array of row objects, or an object `{"rows": [...]}`."""
    result = ParseResult()
    try:
        data = json.loads(raw, parse_float=Decimal, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        result.errors.append(_err(0, None, "Invalid JSON document"))
        return result

    if isinstance(data, dict) and set(data) == {"rows"}:
        data = data["rows"]
    if not isinstance(data, list):
        result.errors.append(
            _err(0, None, "JSON must be an array of rows or an object with a 'rows' array")
        )
        return result
    if not data:
        result.errors.append(_err(0, None, "File contains no data rows"))
        return result
    if len(data) > MAX_BATCH_ROWS:
        result.errors.append(_err(0, None, f"Batch exceeds {MAX_BATCH_ROWS} rows"))
        return result

    result.total = len(data)
    for number, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            result.errors.append(_err(number, None, "Row must be a JSON object"))
            continue
        values = {k: v for k, v in item.items() if v is not None and v != ""}
        result.rows.append(RawRow(number, values))
    return result


def validate_rows(
    raw_rows: list[RawRow], model: type[BaseModel]
) -> tuple[list[tuple[int, Any]], list[dict[str, Any]]]:
    """Validate each row on its own; errors carry the row number and field name."""
    valid: list[tuple[int, Any]] = []
    errors: list[dict[str, Any]] = []
    for row in raw_rows:
        try:
            valid.append((row.number, model.model_validate(row.values)))
        except ValidationError as exc:
            # Only the message is reported (never the submitted value).
            for item in exc.errors(include_input=False, include_url=False, include_context=False):
                message = str(item["msg"]).removeprefix("Value error, ")
                errors.append(_err(row.number, ".".join(map(str, item["loc"])) or None, message))
    return valid, errors


# --------------------------------------------------------------------------- helpers


def _q_qty(value: Decimal) -> Decimal:
    return value.quantize(QTY_Q, rounding=ROUND_HALF_EVEN)


def _q_amt(value: Decimal) -> Decimal:
    return value.quantize(AMT_Q, rounding=ROUND_HALF_EVEN)


def _gross_amount(row: TransactionRow) -> Decimal:
    if row.gross_amount is not None:
        return _q_amt(row.gross_amount)
    return _q_amt(row.quantity * row.price)


def _net_amount(kind: TransactionType, gross: Decimal, commission: Decimal, tax: Decimal) -> Decimal:
    """Signed cash impact on the portfolio (inflows positive, outflows negative)."""
    if kind in (TransactionType.SELL, TransactionType.DEPOSIT, TransactionType.DIVIDEND, TransactionType.COUPON):
        return gross - commission - tax
    return -(gross + commission + tax)  # BUY, WITHDRAWAL, FEE, TAX


def _txn_key(
    portfolio_id: uuid.UUID,
    instrument_id: uuid.UUID | None,
    kind: TransactionType,
    trade_date: datetime,
    quantity: Decimal,
    price: Decimal,
    gross: Decimal,
) -> tuple:
    """Duplicate-detection key: portfolio, instrument, type, trade date, quantity, price, amount."""
    return (
        portfolio_id,
        instrument_id,
        kind,
        trade_date.astimezone(UTC),
        _q_qty(quantity),
        _q_qty(price),
        _q_amt(gross),
    )


@dataclass
class Prepared:
    errors: list[dict[str, Any]] = field(default_factory=list)
    duplicates: int = 0
    accepted: int = 0
    entities: list[Any] = field(default_factory=list)


@dataclass
class _PositionState:
    position: Position | None
    quantity: Decimal
    average_cost: Decimal
    currency: str | None


Handler = Callable[[list[tuple[int, Any]], bool], Awaitable[Prepared]]


# --------------------------------------------------------------------------- service


class IngestionService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def ingest(
        self,
        batch_type: IngestionBatchType,
        raw: bytes,
        source_format: IngestionFormat,
        *,
        actor_id: uuid.UUID,
        actor_role: str,
        request: Request | None = None,
    ) -> IngestionBatch:
        """Process one batch and commit. Returns the batch (status PROCESSED or FAILED)."""
        session = self.session
        file_hash = hashlib.sha256(raw).hexdigest()

        existing_id = await self._processed_batch_id(batch_type, file_hash)
        if existing_id is not None:
            await self._audit_duplicate(batch_type, source_format, existing_id, actor_id, actor_role, request)
            raise DuplicateBatchError(existing_id)

        batch = IngestionBatch(
            batch_type=batch_type,
            source_format=source_format,
            file_hash=file_hash,
            status=IngestionStatus.PENDING,
            submitted_by=actor_id,
        )
        session.add(batch)
        await session.flush()

        model = ROW_MODELS[batch_type]
        parsed = parse_csv(raw, model) if source_format is IngestionFormat.CSV else parse_json(raw)
        valid, row_errors = validate_rows(parsed.rows, model)
        errors = [*parsed.errors, *row_errors]

        handlers: dict[IngestionBatchType, Handler] = {
            IngestionBatchType.TRANSACTIONS: self._prepare_transactions,
            IngestionBatchType.MARKET_PRICES: self._prepare_market_prices,
            IngestionBatchType.EXCHANGE_RATES: self._prepare_exchange_rates,
        }
        prepared = await handlers[batch_type](valid, not errors)
        errors.extend(prepared.errors)
        errors.sort(key=lambda e: e["row"])

        if not errors:
            session.add_all(prepared.entities)

        batch.total_rows = parsed.total
        batch.rejected_rows = len({e["row"] for e in errors if e["row"] > 0})
        batch.duplicate_rows = prepared.duplicates
        batch.accepted_rows = 0 if errors else prepared.accepted
        batch.errors = errors[:MAX_RECORDED_ERRORS]
        batch.status = IngestionStatus.FAILED if errors else IngestionStatus.PROCESSED
        batch.completed_at = datetime.now(UTC)

        await audit_service.record(
            session,
            action=AuditAction.BATCH_INGEST,
            entity_name="IngestionBatch",
            entity_id=batch.id,
            actor_id=actor_id,
            actor_role=actor_role,
            request=request,
            after={
                "batch_type": batch_type,
                "source_format": source_format,
                "status": batch.status,
                "total_rows": batch.total_rows,
                "accepted_rows": batch.accepted_rows,
                "rejected_rows": batch.rejected_rows,
                "duplicate_rows": batch.duplicate_rows,
            },
            calculation_inputs={"file_hash": file_hash},
            status=AuditStatus.FAILED if errors else AuditStatus.SUCCESS,
        )

        try:
            await session.commit()
        except IntegrityError:
            # A concurrent upload of the same payload won the unique (type, hash) index.
            await session.rollback()
            logger.warning("Integrity error while committing ingestion batch", exc_info=True)
            existing_id = await self._processed_batch_id(batch_type, file_hash)
            if existing_id is not None:
                raise DuplicateBatchError(existing_id) from None
            raise

        logger.info(
            "Ingestion batch finished",
            extra={
                "batch_id": str(batch.id),
                "batch_type": batch_type.value,
                "status": batch.status.value,
                "total_rows": batch.total_rows,
                "rejected_rows": batch.rejected_rows,
                "duplicate_rows": batch.duplicate_rows,
            },
        )
        return batch

    # ------------------------------------------------------------------ lookups

    async def _processed_batch_id(self, batch_type: IngestionBatchType, file_hash: str) -> uuid.UUID | None:
        return await self.session.scalar(
            select(IngestionBatch.id).where(
                IngestionBatch.batch_type == batch_type,
                IngestionBatch.file_hash == file_hash,
                IngestionBatch.status == IngestionStatus.PROCESSED,
            )
        )

    async def _audit_duplicate(
        self,
        batch_type: IngestionBatchType,
        source_format: IngestionFormat,
        existing_id: uuid.UUID,
        actor_id: uuid.UUID,
        actor_role: str,
        request: Request | None,
    ) -> None:
        await audit_service.record(
            self.session,
            action=AuditAction.BATCH_INGEST,
            entity_name="IngestionBatch",
            entity_id=existing_id,
            actor_id=actor_id,
            actor_role=actor_role,
            request=request,
            after={
                "batch_type": batch_type,
                "source_format": source_format,
                "reason": "duplicate_file",
                "duplicate_of": existing_id,
            },
            status=AuditStatus.FAILED,
            commit=True,
        )

    async def _active_currencies(self, codes: set[str]) -> set[str]:
        if not codes:
            return set()
        rows = await self.session.scalars(
            select(Currency.code).where(Currency.code.in_(list(codes)), Currency.is_active.is_(True))
        )
        return set(rows)

    async def _load_instruments(self, tickers: set[str]) -> dict[str, Instrument]:
        if not tickers:
            return {}
        rows = await self.session.scalars(select(Instrument).where(Instrument.ticker.in_(list(tickers))))
        return {i.ticker: i for i in rows}

    # ------------------------------------------------------------------ transactions

    async def _prepare_transactions(self, rows: list[tuple[int, Any]], upstream_clean: bool) -> Prepared:
        prep = Prepared()
        if not rows:
            return prep
        models: list[TransactionRow] = [m for _, m in rows]

        portfolio_ids = {m.portfolio_id for m in models}
        portfolios = {
            p.id: p
            for p in await self.session.scalars(select(Portfolio).where(Portfolio.id.in_(list(portfolio_ids))))
        }
        instruments = await self._load_instruments({m.ticker for m in models if m.ticker})
        currencies = await self._active_currencies({m.currency for m in models})

        # Semantic validation against the database.
        candidates: list[tuple[int, TransactionRow, Instrument | None]] = []
        for number, m in rows:
            ok = True
            portfolio = portfolios.get(m.portfolio_id)
            if portfolio is None:
                prep.errors.append(_err(number, "portfolio_id", "Unknown portfolio"))
                ok = False
            elif portfolio.status is not PortfolioStatus.ACTIVE:
                prep.errors.append(_err(number, "portfolio_id", "Portfolio is not active"))
                ok = False
            if m.currency not in currencies:
                prep.errors.append(_err(number, "currency", "Unknown or inactive currency"))
                ok = False
            instrument: Instrument | None = None
            if m.ticker:
                instrument = instruments.get(m.ticker)
                if instrument is None:
                    prep.errors.append(_err(number, "ticker", "Unknown instrument"))
                    ok = False
                elif not instrument.is_active:
                    prep.errors.append(_err(number, "ticker", "Instrument is inactive"))
                    ok = False
                elif instrument.currency != m.currency:
                    prep.errors.append(
                        _err(number, "currency", f"Currency does not match instrument currency {instrument.currency}")
                    )
                    ok = False
            if _gross_amount(m) >= MAX_AMOUNT or abs(m.quantity * m.price) >= MAX_AMOUNT:
                prep.errors.append(_err(number, "gross_amount", "Amount exceeds the supported range"))
                ok = False
            if ok:
                candidates.append((number, m, instrument))

        # Idempotency: skip rows identical to stored transactions or to an earlier row of the file.
        seen = await self._existing_transaction_keys(candidates)
        fresh: list[tuple[int, TransactionRow, Instrument | None]] = []
        for number, m, instrument in candidates:
            key = _txn_key(
                m.portfolio_id,
                instrument.id if instrument else None,
                m.transaction_type,
                m.trade_date,
                m.quantity,
                m.price,
                _gross_amount(m),
            )
            if key in seen:
                prep.duplicates += 1
                continue
            seen.add(key)
            fresh.append((number, m, instrument))

        if not upstream_clean or prep.errors:
            return prep  # Positions are only simulated for an otherwise valid batch.

        positions = await self._simulate_positions(fresh, prep)
        if prep.errors:
            return prep

        # Everything is valid: build the entities (nothing has been mutated before this point).
        for _, m, instrument in fresh:
            gross = _gross_amount(m)
            commission, tax = _q_amt(m.commission), _q_amt(m.tax)
            prep.entities.append(
                Transaction(
                    portfolio_id=m.portfolio_id,
                    instrument_id=instrument.id if instrument else None,
                    transaction_type=m.transaction_type,
                    quantity=_q_qty(m.quantity),
                    price=_q_qty(m.price),
                    gross_amount=gross,
                    commission=commission,
                    tax=tax,
                    net_amount=_net_amount(m.transaction_type, gross, commission, tax),
                    currency=m.currency,
                    trade_date=m.trade_date,
                    settlement_date=(
                        m.settlement_date
                        if m.settlement_date or m.status is not TransactionStatus.SETTLED
                        else m.trade_date
                    ),
                    status=m.status,
                )
            )
        now = datetime.now(UTC)
        for (portfolio_id, instrument_id), state in positions.items():
            if state.position is None:
                prep.entities.append(
                    Position(
                        portfolio_id=portfolio_id,
                        instrument_id=instrument_id,
                        quantity=state.quantity,
                        average_cost_price=state.average_cost,
                        cost_currency=state.currency,
                        last_updated_at=now,
                    )
                )
            else:
                state.position.quantity = state.quantity
                state.position.average_cost_price = state.average_cost
                state.position.cost_currency = state.currency
                state.position.last_updated_at = now
        prep.accepted = len(fresh)
        return prep

    async def _existing_transaction_keys(
        self, candidates: list[tuple[int, TransactionRow, Instrument | None]]
    ) -> set[tuple]:
        if not candidates:
            return set()
        dates = [m.trade_date for _, m, _ in candidates]
        stmt = select(
            Transaction.portfolio_id,
            Transaction.instrument_id,
            Transaction.transaction_type,
            Transaction.trade_date,
            Transaction.quantity,
            Transaction.price,
            Transaction.gross_amount,
        ).where(
            Transaction.portfolio_id.in_(list({m.portfolio_id for _, m, _ in candidates})),
            Transaction.trade_date.between(min(dates), max(dates)),
            Transaction.status != TransactionStatus.CANCELLED,
        )
        return {_txn_key(*row) for row in (await self.session.execute(stmt)).all()}

    async def _simulate_positions(
        self,
        fresh: list[tuple[int, TransactionRow, Instrument | None]],
        prep: Prepared,
    ) -> dict[tuple[uuid.UUID, uuid.UUID], _PositionState]:
        """Apply settled trades chronologically to in-memory position state (rows are locked)."""
        trades = sorted(
            (
                (number, m, instrument)
                for number, m, instrument in fresh
                if m.transaction_type in TRADE_TYPES
                and m.status is TransactionStatus.SETTLED
                and instrument is not None
            ),
            key=lambda item: (item[1].trade_date, item[0]),
        )
        if not trades:
            return {}

        pairs = {(m.portfolio_id, instrument.id) for _, m, instrument in trades if instrument}
        stored = await self.session.scalars(
            select(Position)
            .where(tuple_(Position.portfolio_id, Position.instrument_id).in_(list(pairs)))
            .with_for_update()
        )
        states: dict[tuple[uuid.UUID, uuid.UUID], _PositionState] = {
            (p.portfolio_id, p.instrument_id): _PositionState(
                p, p.quantity, p.average_cost_price, p.cost_currency
            )
            for p in stored
        }

        touched: set[tuple[uuid.UUID, uuid.UUID]] = set()
        for number, m, instrument in trades:
            assert instrument is not None
            key = (m.portfolio_id, instrument.id)
            state = states.setdefault(key, _PositionState(None, Decimal(0), Decimal(0), None))
            quantity, price = _q_qty(m.quantity), _q_qty(m.price)

            if m.transaction_type is TransactionType.BUY:
                if state.currency and state.quantity > 0 and state.currency != m.currency:
                    prep.errors.append(
                        _err(number, "currency", f"Position is held in {state.currency}; currencies cannot be mixed")
                    )
                    continue
                new_quantity = state.quantity + quantity
                state.average_cost = _q_qty((state.quantity * state.average_cost + quantity * price) / new_quantity)
                state.quantity = new_quantity
                state.currency = m.currency
            else:  # SELL
                if quantity > state.quantity:
                    prep.errors.append(
                        _err(number, "quantity", "SELL quantity exceeds the available position")
                    )
                    continue
                state.quantity -= quantity
                if state.quantity == 0:
                    state.average_cost = Decimal(0)
                state.currency = state.currency or m.currency
            touched.add(key)

        return {key: states[key] for key in touched}

    # ------------------------------------------------------------------ market prices

    async def _prepare_market_prices(self, rows: list[tuple[int, Any]], upstream_clean: bool) -> Prepared:
        prep = Prepared()
        if not rows:
            return prep
        models: list[MarketPriceRow] = [m for _, m in rows]
        instruments = await self._load_instruments({m.ticker for m in models})
        currencies = await self._active_currencies({m.currency for m in models})

        candidates: list[tuple[int, MarketPriceRow, Instrument]] = []
        for number, m in rows:
            instrument = instruments.get(m.ticker)
            if instrument is None:
                prep.errors.append(_err(number, "ticker", "Unknown instrument"))
            elif not instrument.is_active:
                prep.errors.append(_err(number, "ticker", "Instrument is inactive"))
            elif m.currency not in currencies:
                prep.errors.append(_err(number, "currency", "Unknown or inactive currency"))
            elif instrument.currency != m.currency:
                prep.errors.append(
                    _err(number, "currency", f"Currency does not match instrument currency {instrument.currency}")
                )
            else:
                candidates.append((number, m, instrument))

        known: dict[tuple, Decimal] = {}
        if candidates:
            dates = [m.price_date for _, m, _ in candidates]
            stmt = select(
                MarketPrice.instrument_id, MarketPrice.price_date, MarketPrice.source, MarketPrice.close_price
            ).where(
                MarketPrice.instrument_id.in_(list({i.id for _, _, i in candidates})),
                MarketPrice.price_date.between(min(dates), max(dates)),
            )
            for instrument_id, price_date, source, close in (await self.session.execute(stmt)).all():
                known[(instrument_id, price_date, source)] = _q_qty(close)

        fresh: list[tuple[MarketPriceRow, Instrument]] = []
        for number, m, instrument in candidates:
            key = (instrument.id, m.price_date, m.source)
            close = _q_qty(m.close_price)
            if key in known:
                if known[key] == close:
                    prep.duplicates += 1
                else:
                    prep.errors.append(
                        _err(number, "close_price", "A different price already exists for this ticker, date and source")
                    )
                continue
            known[key] = close
            fresh.append((m, instrument))

        if upstream_clean and not prep.errors:
            prep.entities = [
                MarketPrice(
                    instrument_id=instrument.id,
                    price_date=m.price_date,
                    close_price=_q_qty(m.close_price),
                    currency=m.currency,
                    source=m.source,
                )
                for m, instrument in fresh
            ]
            prep.accepted = len(fresh)
        return prep

    # ------------------------------------------------------------------ exchange rates

    async def _prepare_exchange_rates(self, rows: list[tuple[int, Any]], upstream_clean: bool) -> Prepared:
        prep = Prepared()
        if not rows:
            return prep
        models: list[ExchangeRateRow] = [m for _, m in rows]
        currencies = await self._active_currencies(
            {m.base_currency for m in models} | {m.quote_currency for m in models}
        )

        candidates: list[tuple[int, ExchangeRateRow]] = []
        for number, m in rows:
            ok = True
            for name in ("base_currency", "quote_currency"):
                if getattr(m, name) not in currencies:
                    prep.errors.append(_err(number, name, "Unknown or inactive currency"))
                    ok = False
            if ok:
                candidates.append((number, m))

        known: dict[tuple, Decimal] = {}
        if candidates:
            dates = [m.rate_date for _, m in candidates]
            stmt = select(
                ExchangeRate.base_currency,
                ExchangeRate.quote_currency,
                ExchangeRate.rate_date,
                ExchangeRate.source,
                ExchangeRate.rate,
            ).where(
                ExchangeRate.base_currency.in_(list({m.base_currency for _, m in candidates})),
                ExchangeRate.quote_currency.in_(list({m.quote_currency for _, m in candidates})),
                ExchangeRate.rate_date.between(min(dates), max(dates)),
            )
            for base, quote, rate_date, source, rate in (await self.session.execute(stmt)).all():
                known[(base, quote, rate_date, source)] = _q_qty(rate)

        fresh: list[ExchangeRateRow] = []
        for number, m in candidates:
            key = (m.base_currency, m.quote_currency, m.rate_date, m.source)
            rate = _q_qty(m.rate)
            if key in known:
                if known[key] == rate:
                    prep.duplicates += 1
                else:
                    prep.errors.append(
                        _err(number, "rate", "A different rate already exists for this pair, date and source")
                    )
                continue
            known[key] = rate
            fresh.append(m)

        if upstream_clean and not prep.errors:
            prep.entities = [
                ExchangeRate(
                    base_currency=m.base_currency,
                    quote_currency=m.quote_currency,
                    rate_date=m.rate_date,
                    rate=_q_qty(m.rate),
                    source=m.source,
                )
                for m in fresh
            ]
            prep.accepted = len(fresh)
        return prep
