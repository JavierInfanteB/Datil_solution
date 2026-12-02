"""Domain enumerations (Section 3 of the plan). Values equal member names so the
Python value, the PostgreSQL enum label and the API payload are identical."""

import enum

from sqlalchemy import Enum as SAEnum


def db_enum(enum_cls: type[enum.Enum], name: str) -> SAEnum:
    """Native PostgreSQL enum bound to a stable type name (used by migrations)."""
    return SAEnum(enum_cls, name=name, native_enum=True, create_constraint=False, validate_strings=True)


class ClientSegment(enum.StrEnum):
    RETAIL = "RETAIL"
    AFFLUENT = "AFFLUENT"
    PRIVATE_BANKING = "PRIVATE_BANKING"
    INSTITUTIONAL = "INSTITUTIONAL"


class ClientStatus(enum.StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    SUSPENDED = "SUSPENDED"


class RiskProfileCategory(enum.StrEnum):
    CONSERVATIVE = "CONSERVATIVE"
    MODERATE = "MODERATE"
    BALANCED = "BALANCED"
    GROWTH = "GROWTH"
    AGGRESSIVE = "AGGRESSIVE"


class LiquidityNeed(enum.StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class KnowledgeLevel(enum.StrEnum):
    NOVICE = "NOVICE"
    INTERMEDIATE = "INTERMEDIATE"
    ADVANCED = "ADVANCED"
    EXPERT = "EXPERT"


class AccountType(enum.StrEnum):
    DISCRETIONARY = "DISCRETIONARY"
    NON_DISCRETIONARY = "NON_DISCRETIONARY"
    EXECUTION_ONLY = "EXECUTION_ONLY"


class AccountStatus(enum.StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    CLOSED = "CLOSED"


class PortfolioStrategy(enum.StrEnum):
    INCOME = "INCOME"
    BALANCED_GROWTH = "BALANCED_GROWTH"
    CAPITAL_PRESERVATION = "CAPITAL_PRESERVATION"
    AGGRESSIVE_EQUITY = "AGGRESSIVE_EQUITY"


class PortfolioStatus(enum.StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    CLOSED = "CLOSED"


class AssetClass(enum.StrEnum):
    EQUITY = "EQUITY"
    FIXED_INCOME_GOV = "FIXED_INCOME_GOV"
    FIXED_INCOME_CORP = "FIXED_INCOME_CORP"
    MUTUAL_FUND = "MUTUAL_FUND"
    ETF = "ETF"
    CASH_EQUIVALENT = "CASH_EQUIVALENT"
    DERIVATIVE = "DERIVATIVE"


class LiquidityTier(enum.StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class PriceSource(enum.StrEnum):
    BMV = "BMV"
    BIVA = "BIVA"
    BLOOMBERG = "BLOOMBERG"
    VALMER = "VALMER"
    MANUAL = "MANUAL"


class TransactionType(enum.StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    DEPOSIT = "DEPOSIT"
    WITHDRAWAL = "WITHDRAWAL"
    DIVIDEND = "DIVIDEND"
    COUPON = "COUPON"
    FEE = "FEE"
    TAX = "TAX"


class TransactionStatus(enum.StrEnum):
    SETTLED = "SETTLED"
    PENDING = "PENDING"
    CANCELLED = "CANCELLED"


class ReconciliationStatus(enum.StrEnum):
    MATCHED = "MATCHED"
    UNMATCHED = "UNMATCHED"
    EXCEPTION = "EXCEPTION"


class AlertType(enum.StrEnum):
    SUITABILITY_BREACH = "SUITABILITY_BREACH"
    CONCENTRATION_LIMIT = "CONCENTRATION_LIMIT"
    DRAWDOWN_THRESHOLD = "DRAWDOWN_THRESHOLD"
    EXPIRATION_MATURITY = "EXPIRATION_MATURITY"
    RECONCILIATION_EXCEPTION = "RECONCILIATION_EXCEPTION"
    PROFILE_EXPIRING = "PROFILE_EXPIRING"  # Section 4.3 (annual risk-profile review)


class AlertSeverity(enum.StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class AlertStatus(enum.StrEnum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"
    OVERRIDDEN = "OVERRIDDEN"


class AuditAction(enum.StrEnum):
    CREATE = "CREATE"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    VALUATION_RUN = "VALUATION_RUN"
    SUITABILITY_OVERRIDE = "SUITABILITY_OVERRIDE"
    BATCH_INGEST = "BATCH_INGEST"
    LOGIN = "LOGIN"
    EXPORT = "EXPORT"


class AuditStatus(enum.StrEnum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class IngestionBatchType(enum.StrEnum):
    TRANSACTIONS = "TRANSACTIONS"
    MARKET_PRICES = "MARKET_PRICES"
    EXCHANGE_RATES = "EXCHANGE_RATES"


class IngestionFormat(enum.StrEnum):
    CSV = "CSV"
    JSON = "JSON"


class IngestionStatus(enum.StrEnum):
    PENDING = "PENDING"
    PROCESSED = "PROCESSED"
    FAILED = "FAILED"


# PostgreSQL type name -> Python enum; single source of truth for models and migrations.
ENUM_TYPES: dict[str, type[enum.Enum]] = {
    "client_segment": ClientSegment,
    "client_status": ClientStatus,
    "risk_profile_category": RiskProfileCategory,
    "liquidity_need": LiquidityNeed,
    "knowledge_level": KnowledgeLevel,
    "account_type": AccountType,
    "account_status": AccountStatus,
    "portfolio_strategy": PortfolioStrategy,
    "portfolio_status": PortfolioStatus,
    "asset_class": AssetClass,
    "liquidity_tier": LiquidityTier,
    "price_source": PriceSource,
    "transaction_type": TransactionType,
    "transaction_status": TransactionStatus,
    "reconciliation_status": ReconciliationStatus,
    "alert_type": AlertType,
    "alert_severity": AlertSeverity,
    "alert_status": AlertStatus,
    "audit_action": AuditAction,
    "audit_status": AuditStatus,
    "ingestion_batch_type": IngestionBatchType,
    "ingestion_format": IngestionFormat,
    "ingestion_status": IngestionStatus,
}
