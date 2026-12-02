"""Widen valuation_positions.weight_pct to NUMERIC(7, 4).

NUMERIC(6, 4) tops out at 99.9999, so a fully invested single-position portfolio (100%) overflowed.

Revision ID: 0003_widen_valuation_weight
Revises: 0002_ingestion_batches
Create Date: 2025-01-03 00:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_widen_valuation_weight"
down_revision: Union[str, None] = "0002_ingestion_batches"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "valuation_positions",
        "weight_pct",
        existing_type=sa.Numeric(6, 4),
        type_=sa.Numeric(7, 4),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "valuation_positions",
        "weight_pct",
        existing_type=sa.Numeric(7, 4),
        type_=sa.Numeric(6, 4),
        existing_nullable=False,
    )
