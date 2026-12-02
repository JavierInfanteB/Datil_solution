"""Initial schema: roles, users, clients, accounts, portfolios, instruments, market data,
transactions, positions, valuations, risk rules, alerts and immutable audit log.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2025-01-01 00:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Frozen copy of the enum labels (migrations must not import mutable application code).
ENUMS: dict[str, tuple[str, ...]] = {
    "client_segment": ("RETAIL", "AFFLUENT", "PRIVATE_BANKING", "INSTITUTIONAL"),
    "client_status": ("ACTIVE", "INACTIVE", "SUSPENDED"),
    "risk_profile_category": ("CONSERVATIVE", "MODERATE", "BALANCED", "GROWTH", "AGGRESSIVE"),
    "liquidity_need": ("HIGH", "MEDIUM", "LOW"),
    "knowledge_level": ("NOVICE", "INTERMEDIATE", "ADVANCED", "EXPERT"),
    "account_type": ("DISCRETIONARY", "NON_DISCRETIONARY", "EXECUTION_ONLY"),
    "account_status": ("ACTIVE", "INACTIVE", "CLOSED"),
    "portfolio_strategy": (
        "INCOME",
        "BALANCED_GROWTH",
        "CAPITAL_PRESERVATION",
        "AGGRESSIVE_EQUITY",
    ),
    "portfolio_status": ("ACTIVE", "INACTIVE", "CLOSED"),
    "asset_class": (
        "EQUITY",
        "FIXED_INCOME_GOV",
        "FIXED_INCOME_CORP",
        "MUTUAL_FUND",
        "ETF",
        "CASH_EQUIVALENT",
        "DERIVATIVE",
    ),
    "liquidity_tier": ("HIGH", "MEDIUM", "LOW"),
    "price_source": ("BMV", "BIVA", "BLOOMBERG", "VALMER", "MANUAL"),
    "transaction_type": (
        "BUY",
        "SELL",
        "DEPOSIT",
        "WITHDRAWAL",
        "DIVIDEND",
        "COUPON",
        "FEE",
        "TAX",
    ),
    "transaction_status": ("SETTLED", "PENDING", "CANCELLED"),
    "reconciliation_status": ("MATCHED", "UNMATCHED", "EXCEPTION"),
    "alert_type": (
        "SUITABILITY_BREACH",
        "CONCENTRATION_LIMIT",
        "DRAWDOWN_THRESHOLD",
        "EXPIRATION_MATURITY",
        "RECONCILIATION_EXCEPTION",
        "PROFILE_EXPIRING",
    ),
    "alert_severity": ("INFO", "WARNING", "CRITICAL"),
    "alert_status": ("OPEN", "ACKNOWLEDGED", "RESOLVED", "OVERRIDDEN"),
    "audit_action": (
        "CREATE",
        "UPDATE",
        "DELETE",
        "VALUATION_RUN",
        "SUITABILITY_OVERRIDE",
        "BATCH_INGEST",
        "LOGIN",
        "EXPORT",
    ),
    "audit_status": ("SUCCESS", "FAILED"),
}

# Precision types (Section 3 of the plan).
QUANTITY = sa.Numeric(18, 6)
AMOUNT = sa.Numeric(18, 4)
PCT_WEIGHT = sa.Numeric(6, 4)
PCT_LIMIT = sa.Numeric(6, 2)
RETURN_PCT = sa.Numeric(8, 4)
TS = sa.DateTime(timezone=True)


def _enum(name: str) -> postgresql.ENUM:
    return postgresql.ENUM(*ENUMS[name], name=name, create_type=False)


def _id() -> sa.Column:
    return sa.Column(
        "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
    )


def _created_at() -> sa.Column:
    return sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False)


def _timestamps() -> list[sa.Column]:
    return [
        _created_at(),
        sa.Column("updated_at", TS, server_default=sa.func.now(), nullable=False),
    ]


def _bool(name: str, default: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), server_default=sa.text(default), nullable=False)


def upgrade() -> None:
    for name, labels in ENUMS.items():
        values = ", ".join(f"'{label}'" for label in labels)
        op.execute(f"CREATE TYPE {name} AS ENUM ({values})")

    # ------------------------------------------------------------------ identity
    op.create_table(
        "roles",
        _id(),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text()),
        _created_at(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    op.create_table(
        "users",
        _id(),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        _bool("is_active", "true"),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], ondelete="RESTRICT"),
    )
    op.create_index("ix_users_role_id", "users", ["role_id"])

    # ------------------------------------------------------------------ catalogs
    op.create_table(
        "currencies",
        sa.Column("code", sa.String(3), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("symbol", sa.String(8)),
        sa.Column("decimals", sa.SmallInteger(), server_default=sa.text("2"), nullable=False),
        _bool("is_active", "true"),
        _created_at(),
        sa.PrimaryKeyConstraint("code"),
    )
    op.create_table(
        "sectors",
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("description", sa.Text()),
        _bool("is_active", "true"),
        _created_at(),
        sa.PrimaryKeyConstraint("code"),
    )
    op.create_table(
        "asset_classes",
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("default_risk_tier", sa.Integer(), nullable=False),
        _bool("is_active", "true"),
        _created_at(),
        sa.PrimaryKeyConstraint("code"),
    )

    # ------------------------------------------------------------------ clients
    op.create_table(
        "clients",
        _id(),
        sa.Column("user_id", sa.Uuid()),
        sa.Column("client_code", sa.String(50), nullable=False),
        sa.Column("first_name", sa.String(150), nullable=False),
        sa.Column("last_name", sa.String(150), nullable=False),
        sa.Column("tax_id", sa.String(50)),
        sa.Column("segment", _enum("client_segment"), nullable=False),
        sa.Column("status", _enum("client_status"), server_default="ACTIVE", nullable=False),
        sa.Column("advisor_id", sa.Uuid()),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("client_code"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["advisor_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_clients_user_id", "clients", ["user_id"])
    op.create_index("ix_clients_segment", "clients", ["segment"])
    op.create_index("ix_clients_advisor_id", "clients", ["advisor_id"])

    op.create_table(
        "risk_profiles",
        _id(),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("profile_category", _enum("risk_profile_category"), nullable=False),
        sa.Column("risk_score", sa.Numeric(5, 2), nullable=False),
        sa.Column("investment_horizon_years", sa.Integer(), nullable=False),
        sa.Column("liquidity_need", _enum("liquidity_need"), nullable=False),
        sa.Column("knowledge_level", _enum("knowledge_level"), nullable=False),
        _bool("esg_preference", "false"),
        sa.Column(
            "restricted_asset_classes",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("consent_signed_at", TS),
        sa.Column("expires_at", TS),
        _created_at(),
        sa.Column("created_by", sa.Uuid()),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "risk_score >= 0 AND risk_score <= 100", name=op.f("ck_risk_profiles_risk_score_range")
        ),
        sa.CheckConstraint(
            "investment_horizon_years > 0", name=op.f("ck_risk_profiles_horizon_positive")
        ),
    )
    op.create_index("ix_risk_profiles_client_id", "risk_profiles", ["client_id"])
    op.create_index("ix_risk_profiles_expires_at", "risk_profiles", ["expires_at"])

    # ------------------------------------------------------------------ accounts / portfolios
    op.create_table(
        "accounts",
        _id(),
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("account_number", sa.String(50), nullable=False),
        sa.Column("account_type", _enum("account_type"), nullable=False),
        sa.Column("status", _enum("account_status"), server_default="ACTIVE", nullable=False),
        sa.Column("opened_at", TS),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_number"),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="RESTRICT"),
    )
    op.create_index("ix_accounts_client_id", "accounts", ["client_id"])

    op.create_table(
        "portfolios",
        _id(),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("portfolio_code", sa.String(50), nullable=False),
        sa.Column("portfolio_name", sa.String(255), nullable=False),
        sa.Column("base_currency", sa.String(3), server_default="MXN", nullable=False),
        sa.Column("strategy", _enum("portfolio_strategy"), nullable=False),
        sa.Column("benchmark_id", sa.String(50)),
        sa.Column("status", _enum("portfolio_status"), server_default="ACTIVE", nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "portfolio_code", name="uq_portfolios_account_code"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["base_currency"], ["currencies.code"], ondelete="RESTRICT"),
    )
    op.create_index("ix_portfolios_account_id", "portfolios", ["account_id"])

    # ------------------------------------------------------------------ instruments
    op.create_table(
        "instruments",
        _id(),
        sa.Column("ticker", sa.String(50), nullable=False),
        sa.Column("isin", sa.String(12)),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("asset_class", _enum("asset_class"), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("issuer", sa.String(255)),
        sa.Column("sector", sa.String(100)),
        sa.Column("risk_tier", sa.Integer(), nullable=False),
        sa.Column("liquidity_tier", _enum("liquidity_tier"), nullable=False),
        sa.Column("maturity_date", sa.Date()),
        sa.Column("coupon_rate", sa.Numeric(8, 4)),
        _bool("is_active", "true"),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ticker"),
        sa.UniqueConstraint("isin"),
        sa.ForeignKeyConstraint(["currency"], ["currencies.code"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["sector"], ["sectors.code"], ondelete="RESTRICT"),
        sa.CheckConstraint("risk_tier BETWEEN 1 AND 5", name=op.f("ck_instruments_risk_tier_range")),
    )
    op.create_index("ix_instruments_asset_class", "instruments", ["asset_class"])
    op.create_index("ix_instruments_issuer", "instruments", ["issuer"])

    # ------------------------------------------------------------------ market data
    op.create_table(
        "market_prices",
        _id(),
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column("price_date", sa.Date(), nullable=False),
        sa.Column("close_price", QUANTITY, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("source", _enum("price_source"), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "instrument_id",
            "price_date",
            "source",
            name="uq_market_prices_instrument_date_source",
        ),
        sa.ForeignKeyConstraint(["instrument_id"], ["instruments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["currency"], ["currencies.code"], ondelete="RESTRICT"),
        sa.CheckConstraint("close_price >= 0", name=op.f("ck_market_prices_close_price_non_negative")),
    )
    op.create_index("ix_market_prices_price_date", "market_prices", ["price_date"])

    op.create_table(
        "exchange_rates",
        _id(),
        sa.Column("base_currency", sa.String(3), nullable=False),
        sa.Column("quote_currency", sa.String(3), nullable=False),
        sa.Column("rate_date", sa.Date(), nullable=False),
        sa.Column("rate", QUANTITY, nullable=False),
        sa.Column("source", _enum("price_source"), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "base_currency",
            "quote_currency",
            "rate_date",
            "source",
            name="uq_exchange_rates_pair_date_source",
        ),
        sa.ForeignKeyConstraint(["base_currency"], ["currencies.code"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["quote_currency"], ["currencies.code"], ondelete="RESTRICT"),
        sa.CheckConstraint("rate > 0", name=op.f("ck_exchange_rates_rate_positive")),
        sa.CheckConstraint(
            "base_currency <> quote_currency", name=op.f("ck_exchange_rates_distinct_currencies")
        ),
    )
    op.create_index("ix_exchange_rates_rate_date", "exchange_rates", ["rate_date"])

    # ------------------------------------------------------------------ transactions / positions
    op.create_table(
        "transactions",
        _id(),
        sa.Column("portfolio_id", sa.Uuid(), nullable=False),
        sa.Column("instrument_id", sa.Uuid()),
        sa.Column("transaction_type", _enum("transaction_type"), nullable=False),
        sa.Column("quantity", QUANTITY, nullable=False),
        sa.Column("price", QUANTITY, nullable=False),
        sa.Column("gross_amount", AMOUNT, nullable=False),
        sa.Column("commission", AMOUNT, nullable=False),
        sa.Column("tax", AMOUNT, nullable=False),
        sa.Column("net_amount", AMOUNT, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("trade_date", TS, nullable=False),
        sa.Column("settlement_date", TS),
        sa.Column("status", _enum("transaction_status"), nullable=False),
        sa.Column("reconciliation_status", _enum("reconciliation_status"), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["portfolio_id"], ["portfolios.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["instrument_id"], ["instruments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["currency"], ["currencies.code"], ondelete="RESTRICT"),
        sa.CheckConstraint("quantity >= 0", name=op.f("ck_transactions_quantity_non_negative")),
    )
    op.create_index("ix_transactions_instrument_id", "transactions", ["instrument_id"])
    op.create_index("ix_transactions_status", "transactions", ["status"])
    op.create_index(
        "ix_transactions_reconciliation_status", "transactions", ["reconciliation_status"]
    )
    op.create_index(
        "ix_transactions_portfolio_trade_date", "transactions", ["portfolio_id", "trade_date"]
    )

    op.create_table(
        "positions",
        _id(),
        sa.Column("portfolio_id", sa.Uuid(), nullable=False),
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", QUANTITY, nullable=False),
        sa.Column("average_cost_price", QUANTITY, nullable=False),
        sa.Column("cost_currency", sa.String(3), nullable=False),
        sa.Column("last_updated_at", TS, server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "portfolio_id", "instrument_id", name="uq_positions_portfolio_instrument"
        ),
        sa.ForeignKeyConstraint(["portfolio_id"], ["portfolios.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["instrument_id"], ["instruments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["cost_currency"], ["currencies.code"], ondelete="RESTRICT"),
    )
    op.create_index("ix_positions_instrument_id", "positions", ["instrument_id"])

    # ------------------------------------------------------------------ valuations
    op.create_table(
        "valuation_snapshots",
        _id(),
        sa.Column("portfolio_id", sa.Uuid(), nullable=False),
        sa.Column("cut_off_date", sa.Date(), nullable=False),
        sa.Column("total_asset_value", AMOUNT, nullable=False),
        sa.Column("cash_balance", AMOUNT, nullable=False),
        sa.Column("total_portfolio_value", AMOUNT, nullable=False),
        sa.Column("total_cost_basis", AMOUNT, nullable=False),
        sa.Column("unrealized_pnl", AMOUNT, nullable=False),
        sa.Column("realized_pnl_ytd", AMOUNT, nullable=False),
        sa.Column("twr_mtd", RETURN_PCT),
        sa.Column("twr_ytd", RETURN_PCT),
        sa.Column("twr_1y", RETURN_PCT),
        sa.Column("twr_inception", RETURN_PCT),
        sa.Column("mwr_xirr", RETURN_PCT),
        sa.Column("methodology_version", sa.String(20), nullable=False),
        sa.Column("calculated_at", TS, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "portfolio_id",
            "cut_off_date",
            "methodology_version",
            name="uq_valuation_snapshots_portfolio_cutoff_method",
        ),
        sa.ForeignKeyConstraint(["portfolio_id"], ["portfolios.id"], ondelete="RESTRICT"),
    )
    op.create_index(
        "ix_valuation_snapshots_portfolio_cutoff",
        "valuation_snapshots",
        ["portfolio_id", "cut_off_date"],
    )

    op.create_table(
        "valuation_positions",
        _id(),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", QUANTITY, nullable=False),
        sa.Column("market_price", QUANTITY, nullable=False),
        sa.Column("fx_rate", QUANTITY, nullable=False),
        sa.Column("accrued_interest", AMOUNT, nullable=False),
        sa.Column("market_value", AMOUNT, nullable=False),
        sa.Column("cost_basis", AMOUNT, nullable=False),
        sa.Column("unrealized_pnl", AMOUNT, nullable=False),
        sa.Column("weight_pct", PCT_WEIGHT, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["snapshot_id"], ["valuation_snapshots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["instrument_id"], ["instruments.id"], ondelete="RESTRICT"),
    )
    op.create_index("ix_valuation_positions_snapshot_id", "valuation_positions", ["snapshot_id"])
    op.create_index(
        "ix_valuation_positions_instrument_id", "valuation_positions", ["instrument_id"]
    )

    # ------------------------------------------------------------------ risk rules / limits
    op.create_table(
        "portfolio_limits",
        _id(),
        sa.Column("portfolio_id", sa.Uuid()),
        sa.Column("segment", _enum("client_segment")),
        sa.Column("rule_code", sa.String(50), nullable=False),
        sa.Column("max_issuer_pct", PCT_LIMIT, nullable=False),
        sa.Column("max_equity_pct", PCT_LIMIT, nullable=False),
        sa.Column("max_illiquid_pct", PCT_LIMIT, nullable=False),
        sa.Column("max_foreign_currency_pct", PCT_LIMIT, nullable=False),
        sa.Column("max_drawdown_pct", PCT_LIMIT, nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["portfolio_id"], ["portfolios.id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "portfolio_id IS NOT NULL OR segment IS NOT NULL",
            name=op.f("ck_portfolio_limits_scope_required"),
        ),
        sa.CheckConstraint(
            "max_issuer_pct BETWEEN 0 AND 100 AND max_equity_pct BETWEEN 0 AND 100 "
            "AND max_illiquid_pct BETWEEN 0 AND 100 AND max_foreign_currency_pct BETWEEN 0 AND 100",
            name=op.f("ck_portfolio_limits_pct_range"),
        ),
        sa.CheckConstraint(
            "max_drawdown_pct BETWEEN -100 AND 0", name=op.f("ck_portfolio_limits_drawdown_range")
        ),
    )
    op.create_index("ix_portfolio_limits_portfolio_id", "portfolio_limits", ["portfolio_id"])
    op.create_index("ix_portfolio_limits_segment", "portfolio_limits", ["segment"])

    op.create_table(
        "risk_rules",
        _id(),
        sa.Column("rule_code", sa.String(50), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("profile_category", _enum("risk_profile_category")),
        sa.Column("max_risk_tier", sa.Integer()),
        sa.Column("max_equity_pct", PCT_LIMIT),
        sa.Column("max_derivative_pct", PCT_LIMIT),
        sa.Column("max_illiquid_pct", PCT_LIMIT),
        sa.Column(
            "definition",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        _bool("is_active", "true"),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("rule_code"),
        sa.CheckConstraint(
            "max_risk_tier IS NULL OR max_risk_tier BETWEEN 1 AND 5",
            name=op.f("ck_risk_rules_max_risk_tier_range"),
        ),
    )
    op.create_index("ix_risk_rules_profile_category", "risk_rules", ["profile_category"])

    # ------------------------------------------------------------------ alerts
    op.create_table(
        "alerts",
        _id(),
        sa.Column("portfolio_id", sa.Uuid(), nullable=False),
        sa.Column("alert_type", _enum("alert_type"), nullable=False),
        sa.Column("severity", _enum("alert_severity"), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("status", _enum("alert_status"), server_default="OPEN", nullable=False),
        sa.Column("resolution_notes", sa.Text()),
        sa.Column("resolved_by", sa.Uuid()),
        _created_at(),
        sa.Column("resolved_at", TS),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["portfolio_id"], ["portfolios.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resolved_by"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_alerts_portfolio_id", "alerts", ["portfolio_id"])
    op.create_index("ix_alerts_status_severity", "alerts", ["status", "severity"])

    # ------------------------------------------------------------------ audit trail
    op.create_table(
        "audit_logs",
        _id(),
        sa.Column("actor_id", sa.Uuid()),
        sa.Column("actor_role", sa.String(50)),
        sa.Column("ip_address", sa.String(45)),
        sa.Column("action", _enum("audit_action"), nullable=False),
        sa.Column("entity_name", sa.String(100), nullable=False),
        sa.Column("entity_id", sa.String(100)),
        sa.Column("before_payload", postgresql.JSONB()),
        sa.Column("after_payload", postgresql.JSONB()),
        sa.Column("calculation_inputs_snapshot", postgresql.JSONB()),
        sa.Column("status", _enum("audit_status"), server_default=sa.text("'SUCCESS'"), nullable=False),
        sa.Column("timestamp", TS, server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="RESTRICT"),
    )
    op.create_index("ix_audit_logs_actor_id", "audit_logs", ["actor_id"])
    op.create_index("ix_audit_logs_entity", "audit_logs", ["entity_name", "entity_id"])
    op.create_index("ix_audit_logs_timestamp", "audit_logs", ["timestamp"])

    # Immutability (RF-10): the audit log is append-only at the database level.
    op.execute(
        """
        CREATE FUNCTION audit_logs_reject_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER trg_audit_logs_immutable BEFORE UPDATE OR DELETE ON audit_logs "
        "FOR EACH ROW EXECUTE FUNCTION audit_logs_reject_mutation()"
    )
    op.execute(
        "CREATE TRIGGER trg_audit_logs_no_truncate BEFORE TRUNCATE ON audit_logs "
        "FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_reject_mutation()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_no_truncate ON audit_logs")
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs")
    op.execute("DROP FUNCTION IF EXISTS audit_logs_reject_mutation()")

    for table in (
        "audit_logs",
        "alerts",
        "risk_rules",
        "portfolio_limits",
        "valuation_positions",
        "valuation_snapshots",
        "positions",
        "transactions",
        "exchange_rates",
        "market_prices",
        "instruments",
        "portfolios",
        "accounts",
        "risk_profiles",
        "clients",
        "asset_classes",
        "sectors",
        "currencies",
        "users",
        "roles",
    ):
        op.drop_table(table)

    for name in ENUMS:
        op.execute(f"DROP TYPE IF EXISTS {name}")
