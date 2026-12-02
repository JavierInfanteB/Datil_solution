import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import AuditAction, AuditStatus, db_enum
from app.models.mixins import TZDateTime, UUIDPrimaryKeyMixin


class AuditLog(UUIDPrimaryKeyMixin, Base):
    """Immutable audit trail (RF-10). UPDATE/DELETE are rejected by a database trigger
    created in the initial migration."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_entity", "entity_name", "entity_id"),)

    # NULL for system jobs.
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    actor_role: Mapped[str | None] = mapped_column(String(50))
    ip_address: Mapped[str | None] = mapped_column(String(45))
    action: Mapped[AuditAction] = mapped_column(db_enum(AuditAction, "audit_action"), nullable=False)
    entity_name: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(100))
    before_payload: Mapped[dict | None] = mapped_column(JSONB)
    after_payload: Mapped[dict | None] = mapped_column(JSONB)
    calculation_inputs_snapshot: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[AuditStatus] = mapped_column(
        db_enum(AuditStatus, "audit_status"),
        default=AuditStatus.SUCCESS,
        server_default=text("'SUCCESS'"),
        nullable=False,
    )
    timestamp: Mapped[datetime] = mapped_column(
        TZDateTime, server_default=func.now(), index=True, nullable=False
    )
