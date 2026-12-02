"""Unit tests for quantitative financial mathematics (RF-03, RF-04).

Covers:
- Mark-to-Market valuation and FX rate resolution (direct, inverse, pivot)
- Accrued coupon interest (Act/365, semi-annual coupons)
- Holdings replay, weighted average cost accounting, and realized P&L
- Multi-currency cash balance tracking
- Market data temporal queries and staleness limits
- Time-Weighted Return (TWR) sub-period geometric compounding
- Money-Weighted Return (MWR / XIRR) root finding and edge case safety
- Annualization
"""

import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.models.enums import TransactionType
from app.services.finance_math import (
    ASSUMED_FACE_VALUE,
    COUPON_PERIOD_MONTHS,
    DAYS_IN_YEAR,
    Holding,
    MarketData,
    OpeningHolding,
    PricePoint,
    RealizedGain,
    TradeRecord,
    ValuationDataError,
    accrued_interest_per_unit,
    add_months,
    annualize,
    cash_balances,
    fx_rate,
    quantize,
    replay_holdings,
    twr_sub_periods,
    xirr,
)


# ====================================================================================
# 1. FX Rate Resolution
# ====================================================================================


def test_fx_rate_identity():
    table = {("USD", "MXN"): Decimal("18.50")}
    assert fx_rate(table, "USD", "USD") == Decimal(1)
    assert fx_rate(table, "MXN", "MXN") == Decimal(1)
    assert fx_rate(table, "EUR", "EUR") == Decimal(1)


def test_fx_rate_direct():
    table = {("USD", "MXN"): Decimal("18.50")}
    assert fx_rate(table, "USD", "MXN") == Decimal("18.50")


def test_fx_rate_inverse():
    table = {("USD", "MXN"): Decimal("20.00")}
    rate = fx_rate(table, "MXN", "USD")
    assert rate == Decimal("0.05")  # 1 / 20.00


def test_fx_rate_multi_hop_pivot():
    # EUR -> USD is 1.10, USD -> MXN is 20.00 => EUR -> MXN = 1.10 * 20.00 = 22.00
    table = {
        ("EUR", "USD"): Decimal("1.10"),
        ("USD", "MXN"): Decimal("20.00"),
    }
    assert fx_rate(table, "EUR", "MXN") == Decimal("22.00")
    # Inverted pivot: MXN -> EUR = (1/20) * (1/1.10)
    mxn_to_eur = fx_rate(table, "MXN", "EUR")
    assert round(float(mxn_to_eur), 6) == round(1.0 / 22.0, 6)


def test_fx_rate_missing_pair_raises_valuation_error():
    table = {("USD", "MXN"): Decimal("18.50")}
    with pytest.raises(ValuationDataError, match="No FX rate available"):
        fx_rate(table, "JPY", "GBP")


# ====================================================================================
# 2. Accrued Interest
# ====================================================================================


def test_add_months():
    d = date(2025, 1, 31)
    # January 31 + 1 month -> February 28 (non-leap year)
    assert add_months(d, 1) == date(2025, 2, 28)
    assert add_months(d, -1) == date(2024, 12, 31)
    assert add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)


def test_accrued_interest_none_cases():
    assert accrued_interest_per_unit(None, date(2030, 6, 15), date(2025, 1, 1)) == Decimal(0)
    assert accrued_interest_per_unit(Decimal("8.50"), None, date(2025, 1, 1)) == Decimal(0)
    # As of date on or after maturity -> zero accrued
    assert accrued_interest_per_unit(Decimal("8.50"), date(2025, 1, 1), date(2025, 1, 1)) == Decimal(0)
    assert accrued_interest_per_unit(Decimal("8.50"), date(2024, 12, 31), date(2025, 1, 1)) == Decimal(0)


def test_accrued_interest_exact_calculation():
    # Bond with 10% coupon, maturity 2030-06-15, as of 2025-01-15
    # Semi-annual coupon steps back: 2025-06-15, 2024-12-15 (last coupon date).
    # Days accrued: 2024-12-15 to 2025-01-15 = 31 days.
    # Accrued = 100 * (10 / 100) * (31 / 365) = 10 * 31 / 365 = 0.849315...
    maturity = date(2030, 6, 15)
    as_of = date(2025, 1, 15)
    coupon = Decimal("10.00")
    accrued = accrued_interest_per_unit(coupon, maturity, as_of)
    expected = ASSUMED_FACE_VALUE * coupon / 100 * Decimal(31) / DAYS_IN_YEAR
    assert accrued == expected


# ====================================================================================
# 3. Transaction Replay, Average Cost & Realized Gains
# ====================================================================================


def test_replay_holdings_buy_accumulation(sample_instrument_id: uuid.UUID):
    trades = [
        TradeRecord(
            on=date(2025, 1, 1),
            order=1,
            kind=TransactionType.BUY,
            instrument_id=sample_instrument_id,
            quantity=Decimal("100"),
            price=Decimal("10.00"),
            net_amount=Decimal("-1000.00"),
            currency="MXN",
        ),
        TradeRecord(
            on=date(2025, 1, 10),
            order=1,
            kind=TransactionType.BUY,
            instrument_id=sample_instrument_id,
            quantity=Decimal("100"),
            price=Decimal("20.00"),
            net_amount=Decimal("-2000.00"),
            currency="MXN",
        ),
    ]
    holdings, realized = replay_holdings(trades, as_of=date(2025, 1, 15))
    assert len(holdings) == 1
    h = holdings[sample_instrument_id]
    assert h.quantity == Decimal("200")
    assert h.average_cost == Decimal("15.000000")  # (100*10 + 100*20) / 200 = 15.00
    assert len(realized) == 0


def test_replay_holdings_partial_sell_with_realized_gain(sample_instrument_id: uuid.UUID):
    trades = [
        TradeRecord(
            on=date(2025, 1, 1),
            order=1,
            kind=TransactionType.BUY,
            instrument_id=sample_instrument_id,
            quantity=Decimal("100"),
            price=Decimal("10.00"),
            net_amount=Decimal("-1000.00"),
            currency="USD",
        ),
        TradeRecord(
            on=date(2025, 1, 15),
            order=1,
            kind=TransactionType.SELL,
            instrument_id=sample_instrument_id,
            quantity=Decimal("40"),
            price=Decimal("15.00"),
            net_amount=Decimal("590.00"),  # 40*15 = 600 gross - 10 comm/tax
            currency="USD",
        ),
    ]
    holdings, realized = replay_holdings(trades, as_of=date(2025, 1, 20))
    h = holdings[sample_instrument_id]
    assert h.quantity == Decimal("60")
    assert h.average_cost == Decimal("10.000000")  # Average cost remains unchanged on SELL
    assert len(realized) == 1
    # Realized gain = net proceeds (590) - qty * avg_cost (40 * 10 = 400) = 190
    assert realized[0].amount == Decimal("190.00")
    assert realized[0].currency == "USD"


def test_replay_holdings_total_sell_resets_average_cost(sample_instrument_id: uuid.UUID):
    trades = [
        TradeRecord(
            on=date(2025, 1, 1),
            order=1,
            kind=TransactionType.BUY,
            instrument_id=sample_instrument_id,
            quantity=Decimal("50"),
            price=Decimal("10.00"),
            net_amount=Decimal("-500.00"),
            currency="MXN",
        ),
        TradeRecord(
            on=date(2025, 1, 15),
            order=1,
            kind=TransactionType.SELL,
            instrument_id=sample_instrument_id,
            quantity=Decimal("50"),
            price=Decimal("12.00"),
            net_amount=Decimal("600.00"),
            currency="MXN",
        ),
    ]
    holdings, realized = replay_holdings(trades, as_of=date(2025, 1, 20))
    assert len(holdings) == 0  # Zero positions are filtered out
    assert len(realized) == 1
    assert realized[0].amount == Decimal("100.00")


def test_replay_holdings_overselling_raises_error(sample_instrument_id: uuid.UUID):
    trades = [
        TradeRecord(
            on=date(2025, 1, 1),
            order=1,
            kind=TransactionType.BUY,
            instrument_id=sample_instrument_id,
            quantity=Decimal("10"),
            price=Decimal("10.00"),
            net_amount=Decimal("-100.00"),
            currency="USD",
        ),
        TradeRecord(
            on=date(2025, 1, 5),
            order=1,
            kind=TransactionType.SELL,
            instrument_id=sample_instrument_id,
            quantity=Decimal("20"),  # Sells 20 but holds 10
            price=Decimal("12.00"),
            net_amount=Decimal("240.00"),
            currency="USD",
        ),
    ]
    with pytest.raises(ValuationDataError, match="sells more than was bought"):
        replay_holdings(trades, as_of=date(2025, 1, 10))


def test_replay_holdings_with_opening_holdings(sample_instrument_id: uuid.UUID, sample_instrument_id_2: uuid.UUID):
    opening = [
        OpeningHolding(
            instrument_id=sample_instrument_id,
            quantity=Decimal("500"),
            average_cost=Decimal("25.00"),
            currency="MXN",
            effective_from=date(2025, 1, 1),
        ),
    ]
    # No trades for sample_instrument_id; opening holding is preserved
    holdings, realized = replay_holdings([], as_of=date(2025, 1, 10), opening=opening)
    assert sample_instrument_id in holdings
    assert holdings[sample_instrument_id].quantity == Decimal("500")
    assert holdings[sample_instrument_id].average_cost == Decimal("25.00")


# ====================================================================================
# 4. Cash Balances
# ====================================================================================


def test_cash_balances_multi_currency():
    trades = [
        TradeRecord(
            on=date(2025, 1, 1),
            order=1,
            kind=TransactionType.DEPOSIT,
            instrument_id=None,
            quantity=Decimal("0"),
            price=Decimal("0"),
            net_amount=Decimal("100000.00"),
            currency="MXN",
        ),
        TradeRecord(
            on=date(2025, 1, 2),
            order=1,
            kind=TransactionType.DEPOSIT,
            instrument_id=None,
            quantity=Decimal("0"),
            price=Decimal("0"),
            net_amount=Decimal("5000.00"),
            currency="USD",
        ),
        TradeRecord(
            on=date(2025, 1, 5),
            order=1,
            kind=TransactionType.BUY,
            instrument_id=uuid.uuid4(),
            quantity=Decimal("100"),
            price=Decimal("20.00"),
            net_amount=Decimal("-2000.00"),
            currency="USD",
        ),
        TradeRecord(
            on=date(2025, 1, 10),
            order=1,
            kind=TransactionType.DIVIDEND,
            instrument_id=None,
            quantity=Decimal("0"),
            price=Decimal("0"),
            net_amount=Decimal("150.00"),
            currency="USD",
        ),
        TradeRecord(
            on=date(2025, 1, 15),
            order=1,
            kind=TransactionType.FEE,
            instrument_id=None,
            quantity=Decimal("0"),
            price=Decimal("0"),
            net_amount=Decimal("-500.00"),
            currency="MXN",
        ),
        # Future trade outside as_of cutoff
        TradeRecord(
            on=date(2025, 2, 1),
            order=1,
            kind=TransactionType.DEPOSIT,
            instrument_id=None,
            quantity=Decimal("0"),
            price=Decimal("0"),
            net_amount=Decimal("50000.00"),
            currency="MXN",
        ),
    ]
    balances = cash_balances(trades, as_of=date(2025, 1, 20))
    assert balances["MXN"] == Decimal("99500.00")  # 100,000 - 500
    assert balances["USD"] == Decimal("3150.00")   # 5,000 - 2,000 + 150


# ====================================================================================
# 5. Market Data Lookups & Staleness Limits
# ====================================================================================


def test_market_data_exact_and_stale_lookups(sample_market_data: MarketData, sample_instrument_id: uuid.UUID):
    # Exact match on 2025-01-15
    p1 = sample_market_data.price(sample_instrument_id, date(2025, 1, 15))
    assert p1.value == Decimal("105.00")

    # Stale lookup within max staleness (3 days after 2025-01-15 <= 7 days)
    p2 = sample_market_data.price(sample_instrument_id, date(2025, 1, 18))
    assert p2.value == Decimal("105.00")
    assert p2.on == date(2025, 1, 15)

    # Stale lookup exceeding max staleness (10 days after 2025-01-15 > 7 days)
    with pytest.raises(ValuationDataError, match="No market price for instrument"):
        sample_market_data.price(sample_instrument_id, date(2025, 1, 26))

    # Lookup before first price date
    with pytest.raises(ValuationDataError):
        sample_market_data.price(sample_instrument_id, date(2024, 12, 31))


# ====================================================================================
# 6. Time-Weighted Return (TWR)
# ====================================================================================


def test_twr_no_flows():
    # Value grows from 100,000 on Jan 1 to 105,000 on Jan 31 with zero intermediate cash flows
    # Return should be exactly (105,000 - 100,000) / 100,000 = 0.05 (5%)
    start = date(2025, 1, 1)
    end = date(2025, 1, 31)
    start_value = Decimal("100000.00")

    def value_at(d: date) -> Decimal:
        return Decimal("105000.00") if d == end else start_value

    twr, subs = twr_sub_periods(start, end, start_value, flows=[], value_at=value_at)
    assert twr == Decimal("0.05")
    assert len(subs) == 1
    assert subs[0].return_fraction == Decimal("0.05")


def test_twr_with_deposit_cash_flow():
    # Jan 1: Portfolio value = 100,000
    # Jan 15: Before deposit, portfolio value grew to 110,000 (+10% in sub-period 1).
    #         Deposit of 50,000 happens at end of Jan 15 -> EOD value = 160,000.
    # Jan 31: Portfolio value grows to 176,000 (+10% in sub-period 2 on 160,000 base).
    # Expected TWR = (1 + 0.10) * (1 + 0.10) - 1 = 1.21 - 1 = 0.21 (21.00%)
    start = date(2025, 1, 1)
    end = date(2025, 1, 31)
    flows = [(date(2025, 1, 15), Decimal("50000.00"))]

    def value_at(d: date) -> Decimal:
        if d == date(2025, 1, 15):
            return Decimal("160000.00")
        if d == end:
            return Decimal("176000.00")
        return Decimal("100000.00")

    twr, subs = twr_sub_periods(start, end, Decimal("100000.00"), flows, value_at)
    assert twr is not None
    assert round(float(twr), 4) == 0.2100
    assert len(subs) == 2
    assert subs[0].return_fraction == Decimal("0.10")
    assert subs[1].return_fraction == Decimal("0.10")


def test_twr_zero_start_value():
    start = date(2025, 1, 1)
    end = date(2025, 1, 31)
    # Portfolio opened on Jan 15 with deposit of 100,000
    flows = [(date(2025, 1, 15), Decimal("100000.00"))]

    def value_at(d: date) -> Decimal:
        if d == date(2025, 1, 15):
            return Decimal("100000.00")
        if d == end:
            return Decimal("105000.00")
        return Decimal("0.00")

    twr, subs = twr_sub_periods(start, end, Decimal("0.00"), flows, value_at)
    # First sub-period (Jan 1-15) starting from 0 is skipped; second sub-period (Jan 15-31) return is 5%
    assert twr == Decimal("0.05")


# ====================================================================================
# 7. Annualization
# ====================================================================================


def test_annualize():
    # Less than 365 days returns None
    assert annualize(Decimal("0.10"), 180) is None

    # Exactly 365 days returns original return
    assert annualize(Decimal("0.10"), 365) == Decimal("0.10")

    # 730 days (2 years) with 21% total return => (1 + 0.21)^(365/730) - 1 = 1.21^0.5 - 1 = 0.10 (10%)
    ann = annualize(Decimal("0.21"), 730)
    assert ann is not None
    assert round(float(ann), 2) == 0.10

    # Total loss (growth <= 0) returns -1
    assert annualize(Decimal("-1.0"), 500) == Decimal("-1")


# ====================================================================================
# 8. Money-Weighted Return (MWR / XIRR)
# ====================================================================================


def test_xirr_standard_positive_return():
    # Invest 100,000 on Jan 1, 2024; value is 110,000 on Jan 1, 2025 (1 year, 10% rate)
    # Sign convention: Inflow to portfolio (investor cash out) = -100,000
    #                  Terminal value / distribution = +110,000
    flows = [
        (date(2024, 1, 1), Decimal("-100000.00")),
        (date(2025, 1, 1), Decimal("110000.00")),
    ]
    rate = xirr(flows)
    assert rate is not None
    assert round(float(rate), 2) == 0.10  # 10% annual IRR


def test_xirr_negative_return():
    # Invest 100,000 on Jan 1, 2024; value is 80,000 on Jan 1, 2025 (1 year, -20% rate)
    flows = [
        (date(2024, 1, 1), Decimal("-100000.00")),
        (date(2025, 1, 1), Decimal("80000.00")),
    ]
    rate = xirr(flows)
    assert rate is not None
    assert round(float(rate), 2) == -0.20  # -20% annual IRR


def test_xirr_edge_cases_no_sign_change():
    # All negative flows (no positive payout) -> None
    assert xirr([(date(2025, 1, 1), Decimal("-100.00")), (date(2025, 1, 15), Decimal("-200.00"))]) is None
    # All positive flows -> None
    assert xirr([(date(2025, 1, 1), Decimal("100.00")), (date(2025, 1, 15), Decimal("200.00"))]) is None
    # Single flow -> None
    assert xirr([(date(2025, 1, 1), Decimal("-100.00"))]) is None
    # Empty flows -> None
    assert xirr([]) is None
