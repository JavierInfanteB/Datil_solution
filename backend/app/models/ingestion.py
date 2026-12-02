import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import IngestionBatchType, IngestionFormat, IngestionStatus, db_enum
from app.models.mixins import TZDateTime, UUIDPrimaryKeyMixin


class IngestionBatch(UUIDPrimaryKeyMixin, Base):
    """Tracking record for one uploaded CSV/JSON batch (RF-02).

    A SHA-256 of the raw payload is kept; only one PROCESSED batch may exist per
    (batch_type, file_hash), which makes re-submitting the same file idempotent.
    """

    __tablename__ = "ingestion_batches"
    __table_args__ = (
        Index(
            "uq_ingestion_batches_processed_hash",
            "batch_type",
            "file_hash",
            unique=True,
            postgresql_where=text("status = 'PROCESSED'"),
        ),
    )

    batch_type: Mapped[IngestionBatchType] = mapped_column(
        db_enum(IngestionBatchType, "ingestion_batch_type"), index=True, nullable=False
    )
    source_format: Mapped[IngestionFormat] = mapped_column(
        db_enum(IngestionFormat, "ingestion_format"), nullable=False
    )
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[IngestionStatus] = mapped_column(
        db_enum(IngestionStatus, "ingestion_status"),
        default=IngestionStatus.PENDING,
        index=True,
        nullable=False,
    )
    total_rows: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"), nullable=False)
    accepted_rows: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"), nullable=False)
    rejected_rows: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"), nullable=False)
    # Rows skipped because an identical record already exists (idempotent re-load).
    duplicate_rows: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"), nullable=False)
    # [{"row": int, "field": str | None, "message": str}] (capped by the service; row 0 = file level).
    errors: Mapped[list] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(TZDateTime, server_default=func.now(), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(TZDateTime)
