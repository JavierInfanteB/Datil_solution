import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import AccountStatus, AccountType, db_enum
from app.models.mixins import TZDateTime, TimestampMixin, UUIDPrimaryKeyMixin


class Account(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "accounts"

    client_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("clients.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    account_number: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    account_type: Mapped[AccountType] = mapped_column(
        db_enum(AccountType, "account_type"), nullable=False
    )
    status: Mapped[AccountStatus] = mapped_column(
        db_enum(AccountStatus, "account_status"),
        default=AccountStatus.ACTIVE,
        server_default=AccountStatus.ACTIVE.value,
        nullable=False,
    )
    opened_at: Mapped[datetime | None] = mapped_column(TZDateTime)
