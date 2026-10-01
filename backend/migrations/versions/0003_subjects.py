"""Subjects: what a question is about, one level above its tags.

Nullable on purpose. A bank built before this has no subjects, and leaving a
question unsorted is better than filing it under a guess — the console can show
what is unsorted and let somebody assign it in bulk.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = '0003_subjects'
down_revision = '0002_reconcile'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('subjects',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('prefix', sa.String(length=8), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.add_column('questions', sa.Column('subject_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_questions_subject_id'), 'questions', ['subject_id'], unique=False)
    op.create_foreign_key('questions_subject_id_fkey', 'questions', 'subjects',
                          ['subject_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint('questions_subject_id_fkey', 'questions', type_='foreignkey')
    op.drop_index(op.f('ix_questions_subject_id'), table_name='questions')
    op.drop_column('questions', 'subject_id')
    op.drop_table('subjects')
