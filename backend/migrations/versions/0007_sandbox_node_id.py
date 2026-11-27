"""Remember which node a lab was created on.

One worker owns the one Docker host today, so every sandbox is reachable over
the shared bridge and nobody has to ask where it is. The moment a second worker
node can create labs — docs/adr-0001 — "where is this candidate's container"
stops being obvious: it lives on whichever node started it, and the terminal has
to be routed there.

This adds that column. It backfills and defaults to "local", which is exactly
the single-node world, so nothing changes until a second node starts stamping
its own id.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = '0007_sandbox_node_id'
down_revision = '0006_proctor_talk'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('sandbox_sessions',
                  sa.Column('node_id', sa.String(length=64), nullable=False,
                            server_default='local'))
    # The default was only to backfill existing rows; new rows get their node
    # from the worker that creates the container.
    op.alter_column('sandbox_sessions', 'node_id', server_default=None)


def downgrade() -> None:
    op.drop_column('sandbox_sessions', 'node_id')
