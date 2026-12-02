"""Ingestion batch tracking (RF-02).

Revision ID: 0002_ingestion_batches
Revises: 0001_initial_schema
Create Date: 2025-01-02 00:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_ingestion_batches"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Frozen copy of the enum labels (migrations must not import mutable application code).
ENUMS: dict[str, tuple[str, ...]] = {
    "ingestion_batch_type": ("TRANSACTIONS", "MARKET_PRICES", "EXCHANGE_RATES"),
    "ingestion_format": ("CSV", "JSON"),
    "ingestion_status": ("PENDING", "PROCESSED", "FAILED"),
}

TS = sa.DateTime(timezone=True)


def _enum(name: str) -> postgresql.ENUM:
    return postgresql.ENUM(*ENUMS[name], name=name, create_type=False)


def upgrade() -> None:
    for name, labels in ENUMS.items():
        values = ", ".join(f"'{label}'" for label in labels)
        op.execute(f"CREATE TYPE {name} AS ENUM ({values})")

    op.create_table(
        "ingestion_batches",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("batch_type", _enum("ingestion_batch_type"), nullable=False),
        sa.Column("source_format", _enum("ingestion_format"), nullable=False),
        sa.Column("file_hash", sa.String(64), nullable=False),
        sa.Column("status", _enum("ingestion_status"), nullable=False),
        sa.Column("total_rows", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("accepted_rows", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("rejected_rows", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("duplicate_rows", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "errors", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column("submitted_by", sa.Uuid()),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", TS),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["submitted_by"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_ingestion_batches_batch_type", "ingestion_batches", ["batch_type"])
    op.create_index("ix_ingestion_batches_status", "ingestion_batches", ["status"])
    op.create_index(
        "uq_ingestion_batches_processed_hash",
        "ingestion_batches",
        ["batch_type", "file_hash"],
        unique=True,
        postgresql_where=sa.text("status = 'PROCESSED'"),
    )


def downgrade() -> None:
    op.drop_table("ingestion_batches")
    for name in ENUMS:
        op.execute(f"DROP TYPE IF EXISTS {name}")
