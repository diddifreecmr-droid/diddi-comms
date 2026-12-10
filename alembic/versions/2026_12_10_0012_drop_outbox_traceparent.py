"""Drop outbox_events.traceparent (ticket 234).

Revision ID: 2026_12_10_0012
Revises: 2026_12_02_0011

Migration 0011 added the column on 2026-12-02 and it ran on staging. Decision 2026-12-02
(standard section 10, rule 5): the ids captured at event creation live in the row payload
under `_ctx`, never in a column of their own. Rows written while 0011 was live only lose a
copy of the traceparent that was used for the publish span; no business data is touched.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2026_12_10_0012"
down_revision: str | None = "2026_12_02_0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("outbox_events", "traceparent")


def downgrade() -> None:
    op.add_column("outbox_events", sa.Column("traceparent", sa.Text(), nullable=True))
