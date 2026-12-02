"""Alert notification center schemas (RF-11)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from pydantic import Field, computed_field, field_validator

from app.models.enums import AlertSeverity, AlertStatus, AlertType
from app.schemas.common import ORMModel, StrictInput

# Resolution SLA by severity (hours from creation).
SLA_HOURS: dict[AlertSeverity, int] = {
    AlertSeverity.CRITICAL: 4,
    AlertSeverity.WARNING: 24,
    AlertSeverity.INFO: 72,
}
# Statuses that stop the SLA clock.
CLOSED_STATUSES = (AlertStatus.RESOLVED, AlertStatus.OVERRIDDEN)
ACTIVE_STATUSES = (AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED)


class AlertRead(ORMModel):
    id: uuid.UUID
    portfolio_id: uuid.UUID
    alert_type: AlertType
    severity: AlertSeverity
    title: str
    description: str | None
    status: AlertStatus
    resolution_notes: str | None
    resolved_by: uuid.UUID | None
    created_at: datetime
    resolved_at: datetime | None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def sla_due_at(self) -> datetime:
        return self.created_at + timedelta(hours=SLA_HOURS[self.severity])

    @computed_field  # type: ignore[prop-decorator]
    @property
    def sla_breached(self) -> bool:
        """True when the alert was (or is being) handled later than its resolution SLA."""
        if self.status in CLOSED_STATUSES and self.resolved_at is not None:
            reference = self.resolved_at
        else:
            reference = datetime.now(UTC)
        return reference > self.sla_due_at


class AlertUpdate(StrictInput):
    """Editable free-text of an alert; status transitions use the dedicated action schemas."""

    description: Annotated[str | None, Field(min_length=1, max_length=4000)] = None


class AlertAcknowledge(StrictInput):
    note: Annotated[str | None, Field(min_length=1, max_length=1000)] = None


class AlertResolve(StrictInput):
    resolution_notes: Annotated[str, Field(min_length=5, max_length=2000)]


class AlertOverride(StrictInput):
    """Accept the exception. Requires the advisor's written justification and client consent."""

    justification: Annotated[str, Field(min_length=20, max_length=2000)]
    client_consent_acknowledged: bool

    @field_validator("client_consent_acknowledged")
    @classmethod
    def _consent_required(cls, value: bool) -> bool:
        if not value:
            raise ValueError("client consent must be acknowledged to override an alert")
        return value


class AlertSummary(ORMModel):
    """Counters for the notification center. `by_severity` / `by_type` cover active alerts only."""

    total: int
    active: int
    by_status: dict[AlertStatus, int]
    by_severity: dict[AlertSeverity, int]
    by_type: dict[AlertType, int]
    sla_breached: int
