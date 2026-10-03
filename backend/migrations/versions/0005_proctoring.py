"""Whether an exam watches the people sitting it.

Three switches rather than one, because they are three different intrusions and
an exam that wants a camera does not necessarily want the room's sound. Nothing
here stores anything: they turn on a live view an invigilator can open while the
attempt runs, and when it ends the streams end with it.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = '0005_proctoring'
down_revision = '0004_images_and_defaults'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('exams', sa.Column('require_camera', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column('exams', 'require_camera', server_default=None)
    op.add_column('exams', sa.Column('require_screen', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column('exams', 'require_screen', server_default=None)
    op.add_column('exams', sa.Column('require_mic', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column('exams', 'require_mic', server_default=None)


def downgrade() -> None:
    op.drop_column('exams', 'require_mic')
    op.drop_column('exams', 'require_screen')
    op.drop_column('exams', 'require_camera')
