import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from app.models.enums import AlertSeverity, AlertStatus, AlertType
from app.schemas.common import ORMModel, StrictInput


class ExceptionKind(StrEnum):
    QUANTITY_MISMATCH = "QUANTITY_MISMATCH"  # stored quantity differs from the transaction history
    COST_MISMATCH = "COST_MISMATCH"  # stored average cost differs from the recomputed one
    MISSING_POSITION = "MISSING_POSITION"  # history implies a holding but no position is stored
    ORPHAN_POSITION = "ORPHAN_POSITION"  # stored position without any supporting transaction
    NEGATIVE_BALANCE = "NEGATIVE_BALANCE"  # history sells more than it buys


class ReconciliationRunRequest(StrictInput):
    """Omit `portfolio_id` to reconcile every portfolio."""

    portfolio_id: uuid.UUID | None = None


class ReconciliationException(ORMModel):
    portfolio_id: uuid.UUID
    instrument_id: uuid.UUID
    ticker: str
    kind: ExceptionKind
    severity: AlertSeverity
    expected_quantity: Decimal
    stored_quantity: Decimal
    expected_average_cost: Decimal
    stored_average_cost: Decimal
    message: str


class ReconciliationRunResult(ORMModel):
    portfolios_checked: int
    positions_checked: int
    matched_positions: int
    exception_count: int
    transactions_matched: int
    transactions_flagged: int
    alerts_created: int
    alerts_updated: int
    alerts_resolved: int
    exceptions: list[ReconciliationException]


class ReconciliationReportRead(ORMModel):
    id: uuid.UUID
    portfolio_id: uuid.UUID
    alert_type: AlertType
    severity: AlertSeverity
    title: str
    description: str | None
    status: AlertStatus
    resolution_notes: str | None
    created_at: datetime
    resolved_at: datetime | None
