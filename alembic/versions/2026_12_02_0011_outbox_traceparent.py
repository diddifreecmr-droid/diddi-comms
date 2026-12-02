"""Store the creating request's traceparent on outbox events (ticket 180, P5).

Revision ID: 2026_12_02_0011
Revises: 2026_10_28_0010
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_12_02_0011"
down_revision: str | None = "2026_10_28_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("outbox_events", sa.Column("traceparent", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("outbox_events", "traceparent")
