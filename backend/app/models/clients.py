import uuid

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import ClientSegment, ClientStatus, db_enum
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Client(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "clients"

    # NULL for advisor-managed clients without portal access.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    client_code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    first_name: Mapped[str] = mapped_column(String(150), nullable=False)
    last_name: Mapped[str] = mapped_column(String(150), nullable=False)
    tax_id: Mapped[str | None] = mapped_column(String(50))  # RFC / CURP / SSN
    segment: Mapped[ClientSegment] = mapped_column(
        db_enum(ClientSegment, "client_segment"), nullable=False, index=True
    )
    status: Mapped[ClientStatus] = mapped_column(
        db_enum(ClientStatus, "client_status"),
        default=ClientStatus.ACTIVE,
        server_default=ClientStatus.ACTIVE.value,
        nullable=False,
    )
    advisor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
