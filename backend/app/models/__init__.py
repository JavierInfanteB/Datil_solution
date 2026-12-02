"""Import every model so that all tables register on `Base.metadata`
(required by Alembic autogenerate and by the seed script)."""

from app.models.accounts import Account
from app.models.alerts import Alert
from app.models.audit import AuditLog
from app.models.catalogs import AssetClassCatalog, Currency, Sector
from app.models.clients import Client
from app.models.ingestion import IngestionBatch
from app.models.instruments import Instrument
from app.models.market_data import ExchangeRate, MarketPrice
from app.models.portfolios import Portfolio
from app.models.positions import Position
from app.models.risk_profiles import RiskProfile
from app.models.risk_rules import PortfolioLimit, RiskRule
from app.models.roles import Role
from app.models.transactions import Transaction
from app.models.users import User
from app.models.valuations import ValuationPosition, ValuationSnapshot

__all__ = [
    "Account",
    "Alert",
    "AssetClassCatalog",
    "AuditLog",
    "Client",
    "Currency",
    "ExchangeRate",
    "IngestionBatch",
    "Instrument",
    "MarketPrice",
    "Portfolio",
    "PortfolioLimit",
    "Position",
    "RiskProfile",
    "RiskRule",
    "Role",
    "Sector",
    "Transaction",
    "User",
    "ValuationPosition",
    "ValuationSnapshot",
]
