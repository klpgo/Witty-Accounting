"""payment reminders for invoices (text in the settings, count per invoice)

Revision ID: c2e4a6b8d0f1
Revises: b4d6f8a0c2e5
Create Date: 2026-12-23

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c2e4a6b8d0f1"
down_revision: Union[str, Sequence[str], None] = "b4d6f8a0c2e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "invoices",
        sa.Column(
            "reminder_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "invoices",
        sa.Column("last_reminder_at", sa.DateTime(), nullable=True),
    )

    op.add_column(
        "global_settings",
        sa.Column("reminder_subject_de", sa.String(255), nullable=True),
    )
    op.add_column(
        "global_settings",
        sa.Column("reminder_body_de", sa.Text(), nullable=True),
    )
    op.add_column(
        "global_settings",
        sa.Column("reminder_subject_en", sa.String(255), nullable=True),
    )
    op.add_column(
        "global_settings",
        sa.Column("reminder_body_en", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("global_settings", "reminder_body_en")
    op.drop_column("global_settings", "reminder_subject_en")
    op.drop_column("global_settings", "reminder_body_de")
    op.drop_column("global_settings", "reminder_subject_de")
    op.drop_column("invoices", "last_reminder_at")
    op.drop_column("invoices", "reminder_count")
