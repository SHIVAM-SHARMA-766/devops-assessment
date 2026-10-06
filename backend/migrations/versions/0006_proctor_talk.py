"""Talking to a watched candidate, and letting one sit without a camera.

Two things the first cut of invigilation did not have.

A candidate whose camera will not open was stopped at the door with nobody to
appeal to. Now they can say what they cannot share, an invigilator decides, and
both the asking and the answer live on the attempt — so an appeal can see that
this person sat it without a camera and that somebody allowed it.

And messages are kept. The pictures still are not: a message sent while the
other side is not connected has to wait somewhere, a candidate who reloads
should not lose what they were told, and "the invigilator said to carry on" is
exactly what an appeal turns on. It is typed text, not a picture of somebody.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = '0006_proctor_talk'
down_revision = '0005_proctoring'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('exam_attempts', sa.Column('proctor_request', sa.JSON(), nullable=True))
    op.add_column('exam_attempts', sa.Column('proctor_waived', sa.JSON(), nullable=False,
                                             server_default=sa.text("'[]'")))
    op.alter_column('exam_attempts', 'proctor_waived', server_default=None)

    op.create_table(
        'proctor_messages',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('attempt_id', sa.Integer(), nullable=False),
        sa.Column('from_role', sa.String(length=16), nullable=False),
        sa.Column('author_id', sa.Integer(), nullable=True),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['attempt_id'], ['exam_attempts.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['author_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_proctor_messages_attempt_id'), 'proctor_messages',
                    ['attempt_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_proctor_messages_attempt_id'), table_name='proctor_messages')
    op.drop_table('proctor_messages')
    op.drop_column('exam_attempts', 'proctor_waived')
    op.drop_column('exam_attempts', 'proctor_request')
