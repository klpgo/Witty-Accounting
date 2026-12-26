"""notice to the issuer when the automatic Hager fetch keeps failing

Revision ID: f5b7d9f1a3c4
Revises: e4a6c8e0f2b3
Create Date: 2026-12-26

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f5b7d9f1a3c4"
down_revision: Union[str, Sequence[str], None] = "e4a6c8e0f2b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "global_settings",
        sa.Column("hager_failure_notified_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("global_settings", "hager_failure_notified_at")
