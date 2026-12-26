"""date of the last email delivery of an invoice

Revision ID: e4a6c8e0f2b3
Revises: d3f5b7c9e1a2
Create Date: 2026-12-26

Invoices delivered by automatic billing get the finalization time as their
send date; for invoices sent manually before this migration the date is not
known.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e4a6c8e0f2b3"
down_revision: Union[str, Sequence[str], None] = "d3f5b7c9e1a2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "invoices",
        sa.Column("email_sent_at", sa.DateTime(), nullable=True),
    )
    op.execute(
        "UPDATE invoices SET email_sent_at = finalized_at "
        "WHERE delivery_status = 'sent' AND finalized_at IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("invoices", "email_sent_at")
