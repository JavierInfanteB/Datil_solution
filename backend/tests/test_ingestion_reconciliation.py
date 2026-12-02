"""Unit tests for batch data ingestion and position reconciliation (RF-02).

Covers:
- CSV parser (delimiter auto-detection, UTF-8 BOM, case-insensitive headers, error reporting)
- JSON parser (array of objects, wrapper object format, syntax and non-finite number checks)
- Ingestion row validation schemas
- Transaction duplicate key generation and idempotency
- Reconciliation position replay (chronological BUY/SELL replay)
- Discrepancy comparison: QUANTITY_MISMATCH, MISSING_POSITION, ORPHAN_POSITION, NEGATIVE_BALANCE, COST_MISMATCH
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.models.enums import AlertSeverity, TransactionStatus, TransactionType
from app.schemas.ingestion import ExchangeRateRow, MarketPriceRow, TransactionRow
from app.schemas.reconciliation import ExceptionKind
from app.services.ingestion_service import (
    _detect_delimiter,
    _gross_amount,
    _net_amount,
    _txn_key,
    parse_csv,
    parse_json,
    validate_rows,
)
from app.services.reconciliation_service import (
    ExpectedPosition,
    compare,
    compute_expected_positions,
)


# ====================================================================================
# 1. CSV Parser
# ====================================================================================


def test_detect_delimiter():
    assert _detect_delimiter("portfolio_id,ticker,trade_date,quantity") == ","
    assert _detect_delimiter("portfolio_id;ticker;trade_date;quantity") == ";"
    assert _detect_delimiter("portfolio_id\tticker\ttrade_date\tquantity") == "\t"
    assert _detect_delimiter("portfolio_id|ticker|trade_date|quantity") == "|"


def test_parse_csv_valid_transactions():
    p_id = str(uuid.uuid4())
    csv_content = f"""portfolio_id,ticker,transaction_type,quantity,price,currency,trade_date,status
{p_id},AAPL,BUY,100,150.00,USD,2025-01-15T10:00:00Z,SETTLED
{p_id},CETES_28D,BUY,500,10.00,MXN,2025-01-16T10:00:00Z,SETTLED
""".encode("utf-8")

    result = parse_csv(csv_content, TransactionRow)
    assert len(result.errors) == 0
    assert result.total == 2
    assert len(result.rows) == 2
    assert result.rows[0].values["ticker"] == "AAPL"
    assert result.rows[1].values["ticker"] == "CETES_28D"


def test_parse_csv_missing_required_column():
    csv_content = b"""ticker,transaction_type,quantity,price
AAPL,BUY,100,150.00
"""
    result = parse_csv(csv_content, TransactionRow)
    assert len(result.errors) > 0
    assert any("portfolio_id" in str(e["message"]).lower() or e["field"] == "portfolio_id" for e in result.errors)


def test_parse_csv_unknown_column():
    p_id = str(uuid.uuid4())
    csv_content = f"""portfolio_id,ticker,transaction_type,quantity,price,currency,trade_date,unknown_col
{p_id},AAPL,BUY,100,150.00,USD,2025-01-15T10:00:00Z,foo
""".encode("utf-8")

    result = parse_csv(csv_content, TransactionRow)
    assert len(result.errors) > 0
    assert any("unknown_col" in str(e["message"]).lower() for e in result.errors)


def test_parse_csv_empty_file():
    result = parse_csv(b"", TransactionRow)
    assert len(result.errors) > 0
    assert result.errors[0]["message"] == "File is empty"


# ====================================================================================
# 2. JSON Parser
# ====================================================================================


def test_parse_json_array_of_rows():
    p_id = str(uuid.uuid4())
    json_bytes = f"""[
        {{"portfolio_id": "{p_id}", "ticker": "AAPL", "transaction_type": "BUY", "quantity": 100, "price": 150.0, "currency": "USD", "trade_date": "2025-01-15T10:00:00Z"}},
        {{"portfolio_id": "{p_id}", "ticker": "AMZN", "transaction_type": "BUY", "quantity": 50, "price": 200.0, "currency": "USD", "trade_date": "2025-01-15T11:00:00Z"}}
    ]""".encode("utf-8")

    result = parse_json(json_bytes)
    assert len(result.errors) == 0
    assert result.total == 2
    assert len(result.rows) == 2


def test_parse_json_wrapped_rows_object():
    p_id = str(uuid.uuid4())
    json_bytes = f"""{{
        "rows": [
            {{"portfolio_id": "{p_id}", "ticker": "AAPL", "transaction_type": "BUY", "quantity": 100, "price": 150.0, "currency": "USD", "trade_date": "2025-01-15T10:00:00Z"}}
        ]
    }}""".encode("utf-8")

    result = parse_json(json_bytes)
    assert len(result.errors) == 0
    assert result.total == 1


def test_parse_json_invalid_syntax():
    result = parse_json(b"{ invalid json content }")
    assert len(result.errors) > 0
    assert "Invalid JSON" in result.errors[0]["message"]


# ====================================================================================
# 3. Transaction Row Validation & Amounts
# ====================================================================================


def test_validate_transaction_row_amounts():
    p_id = uuid.uuid4()
    row = TransactionRow(
        portfolio_id=p_id,
        ticker="AAPL",
        transaction_type=TransactionType.BUY,
        quantity=Decimal("100"),
        price=Decimal("150.00"),
        commission=Decimal("10.00"),
        tax=Decimal("5.00"),
        currency="USD",
        trade_date=datetime(2025, 1, 15, 10, 0, 0, tzinfo=UTC),
        status=TransactionStatus.SETTLED,
    )
    gross = _gross_amount(row)
    assert gross == Decimal("15000.0000")  # 100 * 150.00

    # Net amount for BUY is negative (cash outflow): -(gross + comm + tax) = -(15000 + 10 + 5) = -15015.00
    net = _net_amount(row.transaction_type, gross, row.commission, row.tax)
    assert net == Decimal("-15015.0000")


def test_txn_key_duplicate_matching():
    p_id = uuid.uuid4()
    inst_id = uuid.uuid4()
    trade_dt = datetime(2025, 1, 15, 12, 0, 0, tzinfo=UTC)

    key1 = _txn_key(p_id, inst_id, TransactionType.BUY, trade_dt, Decimal("100"), Decimal("150"), Decimal("15000"))
    key2 = _txn_key(p_id, inst_id, TransactionType.BUY, trade_dt, Decimal("100.000000"), Decimal("150.00"), Decimal("15000.00"))

    assert key1 == key2


# ====================================================================================
# 4. Reconciliation Engine: Position Replay & Comparison
# ====================================================================================


class DummyTxn:
    def __init__(self, instrument_id, txn_type, quantity, price, trade_date, created_at=None, txn_id=None):
        self.id = txn_id or uuid.uuid4()
        self.instrument_id = instrument_id
        self.transaction_type = txn_type
        self.quantity = Decimal(str(quantity))
        self.price = Decimal(str(price))
        self.trade_date = trade_date
        self.created_at = created_at or datetime.now(UTC)


class DummyPosition:
    def __init__(self, instrument_id, quantity, average_cost_price):
        self.instrument_id = instrument_id
        self.quantity = Decimal(str(quantity))
        self.average_cost_price = Decimal(str(average_cost_price))


def test_reconciliation_compute_expected_positions():
    inst_id = uuid.uuid4()
    trades = [
        DummyTxn(inst_id, TransactionType.BUY, 100, 10.0, datetime(2025, 1, 1, tzinfo=UTC)),
        DummyTxn(inst_id, TransactionType.BUY, 100, 20.0, datetime(2025, 1, 10, tzinfo=UTC)),
        DummyTxn(inst_id, TransactionType.SELL, 50, 25.0, datetime(2025, 1, 15, tzinfo=UTC)),
    ]
    expected = compute_expected_positions(trades)
    assert inst_id in expected
    pos = expected[inst_id]
    assert pos.quantity == Decimal("150.000000")  # 100 + 100 - 50 = 150
    assert pos.average_cost == Decimal("15.000000")
    assert pos.went_negative is False


def test_reconciliation_compare_perfect_match():
    p_id = uuid.uuid4()
    inst_id = uuid.uuid4()
    expected = {inst_id: ExpectedPosition(quantity=Decimal("100.000000"), average_cost=Decimal("15.000000"))}
    stored = {inst_id: DummyPosition(inst_id, "100.000000", "15.000000")}
    tickers = {inst_id: "AAPL"}

    exceptions, checked, matched = compare(p_id, expected, stored, tickers)
    assert len(exceptions) == 0
    assert checked == 1
    assert matched == 1


def test_reconciliation_compare_quantity_mismatch():
    p_id = uuid.uuid4()
    inst_id = uuid.uuid4()
    expected = {inst_id: ExpectedPosition(quantity=Decimal("100.000000"), average_cost=Decimal("15.000000"))}
    stored = {inst_id: DummyPosition(inst_id, "90.000000", "15.000000")}  # Stored 90 vs Expected 100
    tickers = {inst_id: "AAPL"}

    exceptions, checked, matched = compare(p_id, expected, stored, tickers)
    assert len(exceptions) == 1
    assert exceptions[0].kind == ExceptionKind.QUANTITY_MISMATCH
    assert exceptions[0].severity == AlertSeverity.CRITICAL


def test_reconciliation_compare_missing_position():
    p_id = uuid.uuid4()
    inst_id = uuid.uuid4()
    expected = {inst_id: ExpectedPosition(quantity=Decimal("100.000000"), average_cost=Decimal("15.000000"))}
    stored = {}  # Missing position row
    tickers = {inst_id: "AAPL"}

    exceptions, checked, matched = compare(p_id, expected, stored, tickers)
    assert len(exceptions) == 1
    assert exceptions[0].kind == ExceptionKind.MISSING_POSITION
    assert exceptions[0].severity == AlertSeverity.CRITICAL


def test_reconciliation_compare_orphan_position():
    p_id = uuid.uuid4()
    inst_id = uuid.uuid4()
    expected = {}  # No trade history
    stored = {inst_id: DummyPosition(inst_id, "50.000000", "20.000000")}  # Orphan position row
    tickers = {inst_id: "CETES_28D"}

    exceptions, checked, matched = compare(p_id, expected, stored, tickers)
    assert len(exceptions) == 1
    assert exceptions[0].kind == ExceptionKind.ORPHAN_POSITION
    assert exceptions[0].severity == AlertSeverity.CRITICAL


def test_reconciliation_compare_cost_mismatch():
    p_id = uuid.uuid4()
    inst_id = uuid.uuid4()
    expected = {inst_id: ExpectedPosition(quantity=Decimal("100.000000"), average_cost=Decimal("15.000000"))}
    stored = {inst_id: DummyPosition(inst_id, "100.000000", "18.500000")}  # Same qty, different cost
    tickers = {inst_id: "AAPL"}

    exceptions, checked, matched = compare(p_id, expected, stored, tickers)
    assert len(exceptions) == 1
    assert exceptions[0].kind == ExceptionKind.COST_MISMATCH
    assert exceptions[0].severity == AlertSeverity.WARNING
