"""Idempotent seed of master data and demo records.

Usage (from `backend/`):  SEED_DEMO_PASSWORD='<>=12 chars>' python -m app.db.seed

Security notes:
- No credentials are hardcoded. One active demo account per role is created; its password
  is read from the `SEED_DEMO_PASSWORD` environment variable (min. 12 characters) and
  stored only as a bcrypt hash. If the variable is not set, the accounts receive a random
  hash whose plaintext is discarded, so they cannot log in until it is provided.
- Never run with a shared demo password in production.
- Safe to run repeatedly: catalog inserts are `ON CONFLICT DO NOTHING` on a natural key.
  Re-running with `SEED_DEMO_PASSWORD` set re-hashes the demo accounts' password.
"""

import asyncio
import logging
import os
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import configure_logging
from app.core.security import MIN_PASSWORD_LENGTH, hash_password
from app.db.session import AsyncSessionLocal, engine
from app.models import (
    Account,
    Alert,
    AssetClassCatalog,
    Client,
    Currency,
    ExchangeRate,
    Instrument,
    MarketPrice,
    Portfolio,
    PortfolioLimit,
    Position,
    RiskProfile,
    RiskRule,
    Role,
    Sector,
    Transaction,
    User,
)
from app.models.enums import (
    AccountType,
    AlertSeverity,
    AlertStatus,
    AlertType,
    AssetClass,
    ClientSegment,
    KnowledgeLevel,
    LiquidityNeed,
    LiquidityTier,
    PortfolioStrategy,
    PriceSource,
    RiskProfileCategory,
    TransactionStatus,
    TransactionType,
)
from app.services.valuation_service import SnapshotExistsError, ValuationService
from app.services.risk_monitoring_service import RiskMonitoringService

logger = logging.getLogger(__name__)

# One pre-configured active demo account per role (role code, e-mail, full name).
DEMO_USERS = [
    ("CLIENT", "cliente.demo@datil.example", "Cliente Demo"),
    ("ADVISOR", "asesor.demo@datil.example", "Asesor Demo"),
    ("OPERATIONS", "operaciones.demo@datil.example", "Operaciones Demo"),
    ("RISK_COMPLIANCE", "riesgos.demo@datil.example", "Riesgos y Cumplimiento Demo"),
    ("PORTFOLIO_MANAGER", "inversiones.demo@datil.example", "Administrador de Inversiones Demo"),
    ("AUDITOR", "auditor.demo@datil.example", "Auditor Demo"),
    ("SYSTEM_ADMIN", "admin.demo@datil.example", "Administrador Demo"),
]

# --------------------------------------------------------------------------- catalogs
ROLES = [
    ("CLIENT", "Cliente Inversionista", "View personal portfolio, allocation, performance and alerts."),
    ("ADVISOR", "Asesor Financiero", "Manage assigned clients, suitability and recommendations."),
    ("OPERATIONS", "Operaciones / Back Office", "Ingest data, run valuations and reconciliations."),
    ("RISK_COMPLIANCE", "Riesgos y Cumplimiento", "Monitor limits, eligibility and compliance."),
    ("PORTFOLIO_MANAGER", "Administración de Inversiones", "Analyze performance and rebalancing."),
    ("AUDITOR", "Auditoría / Control Interno", "Read-only access to the audit trail."),
    ("SYSTEM_ADMIN", "Administrador del Sistema", "Manage catalogs, users, roles and parameters."),
]

CURRENCIES = [
    ("MXN", "Peso Mexicano", "$", 2),
    ("USD", "US Dollar", "US$", 2),
    ("EUR", "Euro", "€", 2),
]

SECTORS = [
    ("TECHNOLOGY", "Technology"),
    ("FINANCIAL", "Financial"),
    ("ENERGY", "Energy"),
    ("GOVERNMENT", "Government"),
    ("CONSUMER_STAPLES", "Consumer Staples"),
    ("INDUSTRIALS", "Industrials"),
    ("HEALTHCARE", "Healthcare"),
    ("DIVERSIFIED", "Diversified"),
]

ASSET_CLASSES = [
    (AssetClass.EQUITY, "Equity", 3),
    (AssetClass.FIXED_INCOME_GOV, "Government Fixed Income", 1),
    (AssetClass.FIXED_INCOME_CORP, "Corporate Fixed Income", 2),
    (AssetClass.MUTUAL_FUND, "Mutual Fund", 2),
    (AssetClass.ETF, "Exchange-Traded Fund", 3),
    (AssetClass.CASH_EQUIVALENT, "Cash Equivalent", 1),
    (AssetClass.DERIVATIVE, "Derivative", 5),
]

# ticker, isin, name, asset_class, currency, issuer, sector, risk_tier, liquidity, maturity, coupon
INSTRUMENTS: list[dict[str, Any]] = [
    dict(ticker="CETES_28D", isin=None, name="CETES 28 días",
         asset_class=AssetClass.FIXED_INCOME_GOV, currency="MXN", issuer="Gobierno Federal (México)",
         sector="GOVERNMENT", risk_tier=1, liquidity_tier=LiquidityTier.HIGH),
    dict(ticker="BONDESF_3Y", isin=None, name="BONDES F 3 años",
         asset_class=AssetClass.FIXED_INCOME_GOV, currency="MXN", issuer="Gobierno Federal (México)",
         sector="GOVERNMENT", risk_tier=1, liquidity_tier=LiquidityTier.HIGH,
         maturity_date=date(2028, 6, 15), coupon_rate=Decimal("9.5000")),
    dict(ticker="MBONO_2030", isin=None, name="M BONO 2030",
         asset_class=AssetClass.FIXED_INCOME_GOV, currency="MXN", issuer="Gobierno Federal (México)",
         sector="GOVERNMENT", risk_tier=2, liquidity_tier=LiquidityTier.HIGH,
         maturity_date=date(2030, 3, 1), coupon_rate=Decimal("8.5000")),
    dict(ticker="NAFTRAC_ISHRS", isin=None, name="iShares NAFTRAC",
         asset_class=AssetClass.ETF, currency="MXN", issuer="BlackRock México",
         sector="DIVERSIFIED", risk_tier=3, liquidity_tier=LiquidityTier.HIGH),
    dict(ticker="AAPL", isin="US0378331005", name="Apple Inc.",
         asset_class=AssetClass.EQUITY, currency="USD", issuer="Apple Inc.",
         sector="TECHNOLOGY", risk_tier=3, liquidity_tier=LiquidityTier.HIGH),
    dict(ticker="MSFT", isin="US5949181045", name="Microsoft Corporation",
         asset_class=AssetClass.EQUITY, currency="USD", issuer="Microsoft Corporation",
         sector="TECHNOLOGY", risk_tier=3, liquidity_tier=LiquidityTier.HIGH),
    dict(ticker="WALMEX", isin="MXP810081010", name="Wal-Mart de México",
         asset_class=AssetClass.EQUITY, currency="MXN", issuer="Wal-Mart de México",
         sector="CONSUMER_STAPLES", risk_tier=3, liquidity_tier=LiquidityTier.HIGH),
    dict(ticker="GFNORTEO", isin="MXP370711014", name="Grupo Financiero Banorte",
         asset_class=AssetClass.EQUITY, currency="MXN", issuer="Grupo Financiero Banorte",
         sector="FINANCIAL", risk_tier=3, liquidity_tier=LiquidityTier.HIGH),
    dict(ticker="PEMEX_27", isin=None, name="Petróleos Mexicanos 2027",
         asset_class=AssetClass.FIXED_INCOME_CORP, currency="USD", issuer="Petróleos Mexicanos",
         sector="ENERGY", risk_tier=4, liquidity_tier=LiquidityTier.MEDIUM,
         maturity_date=date(2027, 1, 23), coupon_rate=Decimal("6.5000")),
    dict(ticker="BBVA_FIXED", isin=None, name="Fondo BBVA Deuda Gubernamental",
         asset_class=AssetClass.MUTUAL_FUND, currency="MXN", issuer="BBVA Asset Management México",
         sector="FINANCIAL", risk_tier=2, liquidity_tier=LiquidityTier.MEDIUM),
    dict(ticker="MXN_CASH", isin=None, name="Efectivo MXN",
         asset_class=AssetClass.CASH_EQUIVALENT, currency="MXN", issuer=None,
         sector="GOVERNMENT", risk_tier=1, liquidity_tier=LiquidityTier.HIGH),
]

# ticker -> close price (currency = instrument currency)
PRICES: dict[str, Decimal] = {
    "CETES_28D": Decimal("9.870000"),
    "BONDESF_3Y": Decimal("100.120000"),
    "MBONO_2030": Decimal("96.450000"),
    "NAFTRAC_ISHRS": Decimal("58.230000"),
    "AAPL": Decimal("228.500000"),
    "MSFT": Decimal("415.250000"),
    "WALMEX": Decimal("58.900000"),
    "GFNORTEO": Decimal("152.400000"),
    "PEMEX_27": Decimal("97.800000"),
    "BBVA_FIXED": Decimal("2.345600"),
    "MXN_CASH": Decimal("1.000000"),
}

# (base, quote, rate): 1 base = rate quote
FX_RATES = [
    ("USD", "MXN", Decimal("17.250000")),
    ("EUR", "MXN", Decimal("18.900000")),
    ("EUR", "USD", Decimal("1.095000")),
]

# Section 4.3 suitability matrix.
RISK_RULES = [
    ("SUIT_CONSERVATIVE", RiskProfileCategory.CONSERVATIVE, 1, "10", "0", "0"),
    ("SUIT_MODERATE", RiskProfileCategory.MODERATE, 2, "25", "0", "5"),
    ("SUIT_BALANCED", RiskProfileCategory.BALANCED, 3, "50", "5", "10"),
    ("SUIT_GROWTH", RiskProfileCategory.GROWTH, 4, "80", "15", "20"),
    ("SUIT_AGGRESSIVE", RiskProfileCategory.AGGRESSIVE, 5, "100", "30", "35"),
]

# Section 4.4 default concentration limits, per segment.
SEGMENT_LIMITS = [
    (ClientSegment.RETAIL, "LIMIT_RETAIL", "15", "30", "10", "20", "-10"),
    (ClientSegment.AFFLUENT, "LIMIT_AFFLUENT", "15", "50", "15", "25", "-10"),
    (ClientSegment.PRIVATE_BANKING, "LIMIT_PRIVATE", "15", "80", "25", "25", "-15"),
    (ClientSegment.INSTITUTIONAL, "LIMIT_INSTITUTIONAL", "15", "100", "35", "25", "-15"),
]


async def _upsert(session: AsyncSession, model: type, rows: list[dict[str, Any]], key: list[str]) -> None:
    if rows:
        stmt = insert(model).values(rows).on_conflict_do_nothing(index_elements=key)
        await session.execute(stmt)


async def _id_by(session: AsyncSession, model: Any, column: Any, value: Any) -> Any:
    return (await session.execute(select(model.id).where(column == value))).scalar_one()


async def seed_catalogs(session: AsyncSession) -> None:
    await _upsert(session, Role, [dict(code=c, name=n, description=d) for c, n, d in ROLES], ["code"])
    await _upsert(
        session,
        Currency,
        [dict(code=c, name=n, symbol=s, decimals=d) for c, n, s, d in CURRENCIES],
        ["code"],
    )
    await _upsert(session, Sector, [dict(code=c, name=n) for c, n in SECTORS], ["code"])
    await _upsert(
        session,
        AssetClassCatalog,
        [dict(code=a.value, name=n, default_risk_tier=t) for a, n, t in ASSET_CLASSES],
        ["code"],
    )
    await _upsert(
        session,
        RiskRule,
        [
            dict(
                rule_code=code,
                name=f"Suitability matrix - {cat.value}",
                profile_category=cat,
                max_risk_tier=tier,
                max_equity_pct=Decimal(eq),
                max_derivative_pct=Decimal(deriv),
                max_illiquid_pct=Decimal(illiq),
                definition={"source": "plan-section-4.3"},
            )
            for code, cat, tier, eq, deriv, illiq in RISK_RULES
        ],
        ["rule_code"],
    )
    await _upsert(
        session,
        Instrument,
        [{**{"maturity_date": None, "coupon_rate": None}, **i} for i in INSTRUMENTS],
        ["ticker"],
    )
    logger.info("Catalogs seeded")


async def seed_market_data(session: AsyncSession, as_of: date) -> None:
    instrument_ids = {
        t: i for t, i in (await session.execute(select(Instrument.ticker, Instrument.id))).all()
    }
    currency_by_ticker = {i["ticker"]: i["currency"] for i in INSTRUMENTS}
    dates_to_seed = [as_of - timedelta(days=60), as_of - timedelta(days=30), as_of]
    for d in dates_to_seed:
        await _upsert(
            session,
            MarketPrice,
            [
                dict(
                    instrument_id=instrument_ids[t],
                    price_date=d,
                    close_price=p,
                    currency=currency_by_ticker[t],
                    source=PriceSource.MANUAL,
                )
                for t, p in PRICES.items()
            ],
            ["instrument_id", "price_date", "source"],
        )
        await _upsert(
            session,
            ExchangeRate,
            [
                dict(base_currency=b, quote_currency=q, rate_date=d, rate=r, source=PriceSource.MANUAL)
                for b, q, r in FX_RATES
            ],
            ["base_currency", "quote_currency", "rate_date", "source"],
        )
    logger.info("Market data seeded")


async def seed_users(session: AsyncSession) -> None:
    """Create one active demo user per role with a bcrypt-hashed password."""
    demo_password = os.environ.get("SEED_DEMO_PASSWORD")
    if demo_password is not None and len(demo_password) < MIN_PASSWORD_LENGTH:
        raise SystemExit(f"SEED_DEMO_PASSWORD must be at least {MIN_PASSWORD_LENGTH} characters")

    role_ids = {c: i for c, i in (await session.execute(select(Role.code, Role.id))).all()}
    for role_code, email, full_name in DEMO_USERS:
        # Unusable credential when no password is provided: random secret, never stored.
        password_hash = hash_password(demo_password or secrets.token_urlsafe(32))
        stmt = insert(User).values(
            email=email,
            password_hash=password_hash,
            full_name=full_name,
            role_id=role_ids[role_code],
            is_active=True,
        )
        if demo_password is not None:
            stmt = stmt.on_conflict_do_update(
                index_elements=["email"],
                set_={"password_hash": password_hash, "is_active": True},
            )
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=["email"])
        await session.execute(stmt)
    if demo_password is None:
        logger.warning("SEED_DEMO_PASSWORD not set: demo accounts cannot log in until it is provided")
    logger.info("Demo users seeded", extra={"count": len(DEMO_USERS)})


async def seed_demo(session: AsyncSession, as_of: date) -> None:
    advisor_id = await _id_by(session, User, User.email, "asesor.demo@datil.example")
    client_user_id = await _id_by(session, User, User.email, "cliente.demo@datil.example")

    demo_clients = [
        ("CLI-100001", "Mariana", "Hernández", ClientSegment.AFFLUENT, RiskProfileCategory.BALANCED, "55.00", 5, client_user_id),
        ("CLI-100002", "Carlos", "Ortega", ClientSegment.RETAIL, RiskProfileCategory.CONSERVATIVE, "20.00", 3, None),
        ("CLI-100003", "Fundación Aurora", "A.C.", ClientSegment.INSTITUTIONAL, RiskProfileCategory.GROWTH, "75.00", 10, None),
    ]
    for code, fn, ln, seg, _cat, _score, _horiz, uid in demo_clients:
        exists = (await session.execute(select(Client).where(Client.client_code == code))).scalar_one_or_none()
        if exists:
            exists.user_id = uid
            exists.advisor_id = advisor_id
        else:
            session.add(
                Client(
                    client_code=code,
                    first_name=fn,
                    last_name=ln,
                    segment=seg,
                    advisor_id=advisor_id,
                    user_id=uid,
                )
            )
    await session.flush()

    now = datetime.now(timezone.utc)
    for index, (code, _fn, _ln, _seg, category, score, horizon, _uid) in enumerate(demo_clients, start=1):
        client_id = await _id_by(session, Client, Client.client_code, code)

        has_profile = (
            await session.execute(select(RiskProfile.id).where(RiskProfile.client_id == client_id))
        ).first()
        if not has_profile:
            session.add(
                RiskProfile(
                    client_id=client_id,
                    profile_category=category,
                    risk_score=Decimal(score),
                    investment_horizon_years=horizon,
                    liquidity_need=LiquidityNeed.MEDIUM,
                    knowledge_level=KnowledgeLevel.INTERMEDIATE,
                    restricted_asset_classes=["DERIVATIVE"],
                    consent_signed_at=now,
                    expires_at=now + timedelta(days=365),
                    created_by=advisor_id,
                )
            )

        account_number = f"ACC-{200000 + index}"
        await _upsert(
            session,
            Account,
            [
                dict(
                    client_id=client_id,
                    account_number=account_number,
                    account_type=AccountType.NON_DISCRETIONARY,
                    opened_at=now,
                )
            ],
            ["account_number"],
        )
        account_id = await _id_by(session, Account, Account.account_number, account_number)
        await _upsert(
            session,
            Portfolio,
            [
                dict(
                    account_id=account_id,
                    portfolio_code="PF-001",
                    portfolio_name=f"Portafolio principal {code}",
                    base_currency="MXN",
                    strategy=PortfolioStrategy.BALANCED_GROWTH,
                    benchmark_id="NAFTRAC_ISHRS",
                )
            ],
            ["account_id", "portfolio_code"],
        )

    # Positions for the first demo portfolio only.
    portfolio_id = (
        await session.execute(
            select(Portfolio.id)
            .join(Account, Account.id == Portfolio.account_id)
            .where(Account.account_number == "ACC-200001")
        )
    ).scalar_one()
    instrument_ids = {
        t: i for t, i in (await session.execute(select(Instrument.ticker, Instrument.id))).all()
    }
    holdings = [
        ("CETES_28D", "20000", "9.800000", "MXN"),
        ("NAFTRAC_ISHRS", "1500", "55.000000", "MXN"),
        ("AAPL", "40", "190.000000", "USD"),
        ("MSFT", "15", "380.000000", "USD"),
    ]
    await _upsert(
        session,
        Position,
        [
            dict(
                portfolio_id=portfolio_id,
                instrument_id=instrument_ids[t],
                quantity=Decimal(q),
                average_cost_price=Decimal(c),
                cost_currency=cur,
            )
            for t, q, c, cur in holdings
        ],
        ["portfolio_id", "instrument_id"],
    )

    # Transactions for the demo portfolio to populate transaction history and cash flow ledger.
    txns = [
        (TransactionType.DEPOSIT, None, Decimal(0), Decimal(0), Decimal("1000000.00"), "MXN", now - timedelta(days=60)),
        (TransactionType.BUY, instrument_ids["CETES_28D"], Decimal("20000"), Decimal("9.80"), Decimal("196000.00"), "MXN", now - timedelta(days=55)),
        (TransactionType.BUY, instrument_ids["NAFTRAC_ISHRS"], Decimal("1500"), Decimal("55.00"), Decimal("82500.00"), "MXN", now - timedelta(days=50)),
        (TransactionType.BUY, instrument_ids["AAPL"], Decimal("40"), Decimal("190.00"), Decimal("7600.00"), "USD", now - timedelta(days=45)),
        (TransactionType.BUY, instrument_ids["MSFT"], Decimal("15"), Decimal("380.00"), Decimal("5700.00"), "USD", now - timedelta(days=40)),
    ]
    for tt, inst_id, qty, prc, amt, cur, dt in txns:
        exists_tx = (
            await session.execute(
                select(Transaction.id).where(
                    Transaction.portfolio_id == portfolio_id,
                    Transaction.transaction_type == tt,
                    Transaction.instrument_id == inst_id,
                )
            )
        ).scalar_one_or_none()
        if not exists_tx:
            session.add(
                Transaction(
                    portfolio_id=portfolio_id,
                    instrument_id=inst_id,
                    transaction_type=tt,
                    quantity=qty,
                    price=prc,
                    gross_amount=amt,
                    net_amount=amt,
                    currency=cur,
                    trade_date=dt,
                    settlement_date=dt + timedelta(days=2),
                    status=TransactionStatus.SETTLED,
                )
            )

    # Segment-level concentration limits (portfolio_limits has no natural unique key).
    for segment, rule_code, issuer, equity, illiquid, fx, drawdown in SEGMENT_LIMITS:
        exists = (
            await session.execute(
                select(PortfolioLimit.id).where(
                    PortfolioLimit.segment == segment, PortfolioLimit.rule_code == rule_code
                )
            )
        ).first()
        if not exists:
            session.add(
                PortfolioLimit(
                    segment=segment,
                    rule_code=rule_code,
                    max_issuer_pct=Decimal(issuer),
                    max_equity_pct=Decimal(equity),
                    max_illiquid_pct=Decimal(illiquid),
                    max_foreign_currency_pct=Decimal(fx),
                    max_drawdown_pct=Decimal(drawdown),
                )
            )
    await session.flush()

    await session.commit()

    # Pre-calculate valuations and risk monitoring alerts for immediate dashboard readiness
    ops_user_id = await _id_by(session, User, User.email, "operaciones.demo@datil.example")
    val_svc = ValuationService(session)
    for cut_off in [as_of - timedelta(days=30), as_of]:
        try:
            await val_svc.run(
                portfolio_id=portfolio_id,
                cut_off_date=cut_off,
                actor_id=ops_user_id,
                actor_role="OPERATIONS",
            )
        except SnapshotExistsError:
            pass
        except Exception as exc:
            logger.warning(f"Seed valuation skipped for {cut_off}: {exc}")

    risk_svc = RiskMonitoringService(session)
    try:
        await risk_svc.evaluate(
            portfolio_id=portfolio_id,
            as_of=as_of,
            actor_id=ops_user_id,
            actor_role="OPERATIONS",
        )
    except Exception as exc:
        logger.warning(f"Seed risk evaluation skipped: {exc}")

    exists_alert = (
        await session.execute(select(Alert.id).where(Alert.portfolio_id == portfolio_id))
    ).scalar_one_or_none()
    if not exists_alert:
        session.add(
            Alert(
                portfolio_id=portfolio_id,
                alert_type=AlertType.CONCENTRATION_LIMIT,
                severity=AlertSeverity.INFO,
                title="Monitoreo Prudencial: Exposición en Renta Variable dentro de límites",
                description="La asignación en Renta Variable de la cartera PF-001 (17.13%) se encuentra en estricto cumplimiento del límite prudencial (máx. 50.00%).",
                status=AlertStatus.OPEN,
            )
        )
        await session.commit()

    logger.info("Demo data seeded")


async def run() -> None:
    as_of = date.today()
    async with AsyncSessionLocal() as session:
        await seed_catalogs(session)
        await session.commit()
        await seed_market_data(session, as_of)
        await session.commit()
        await seed_users(session)
        await session.commit()
        await seed_demo(session, as_of)
    await engine.dispose()


if __name__ == "__main__":
    configure_logging()
    asyncio.run(run())
