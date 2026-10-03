"""Pictures a question can refer to, and what a subject is worth by default.

Images are a table rather than a column on the question, because the markdown
refers to them by id: the same screenshot can illustrate two questions, and
rewriting one should not take its picture away from the other.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = '0004_images_and_defaults'
down_revision = '0003_subjects'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('question_images',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('stored_name', sa.String(length=128), nullable=False),
    sa.Column('media_type', sa.String(length=64), nullable=False),
    sa.Column('byte_size', sa.Integer(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('alt', sa.String(length=255), nullable=False),
    sa.Column('uploaded_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_question_images_sha256'), 'question_images', ['sha256'], unique=False)
    # A server default for the subjects that already exist; dropped again so
    # the column's value comes from the application, like every other one.
    op.add_column('subjects', sa.Column('default_marks', sa.Float(), nullable=False,
                                        server_default="1.0"))
    op.alter_column('subjects', 'default_marks', server_default=None)
    op.add_column('subjects', sa.Column('default_negative_percent', sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column('subjects', 'default_negative_percent')
    op.drop_column('subjects', 'default_marks')
    op.drop_index(op.f('ix_question_images_sha256'), table_name='question_images')
    op.drop_table('question_images')
