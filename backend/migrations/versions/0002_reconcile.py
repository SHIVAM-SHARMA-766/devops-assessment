"""Reconcile databases that were built by the old patch list.

The baseline is what the models say. A database created before migrations was
built by `create_all` plus a list of additive `ALTER TABLE` statements, and that
list could only ever add a column — so three things it could not do were never
done, and only showed up when the models and the database were finally compared:

  * `exam_questions.row_id` was added as a bare integer. The model has always
    declared it a foreign key with ON DELETE CASCADE, so on those databases
    deleting a blueprint row left exam questions pointing at nothing.
  * `exams.form_id` likewise: deleting a registration form left exams referring
    to a form that was gone.
  * the gin index on `questions.tags` existed only where the patch list had run,
    so a fresh installation filtered the bank by reading every question in it.

The rest is drift. The same column ended up JSON on one installation and JSONB
on another depending on when it was created, which is exactly the kind of thing
that works everywhere until it does not. Everything here is written to be safe
to run on a database that is already correct.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_reconcile"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def _has_constraint(name: str) -> bool:
    return bool(op.get_bind().scalar(
        sa.text("SELECT 1 FROM pg_constraint WHERE conname = :name"), {"name": name}))


def _has_column(table: str, column: str) -> bool:
    return bool(op.get_bind().scalar(
        sa.text("SELECT 1 FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = :t AND column_name = :c"),
        {"t": table, "c": column}))


def upgrade() -> None:
    bind = op.get_bind()

    # -- the two missing foreign keys -------------------------------------- #
    # Orphans first: a row pointing at something already deleted would stop the
    # constraint being created, and it is not evidence of anything worth keeping.
    bind.execute(sa.text(
        "UPDATE exam_questions SET row_id = NULL WHERE row_id IS NOT NULL "
        "AND row_id NOT IN (SELECT id FROM exam_rows)"))
    op.execute("CREATE INDEX IF NOT EXISTS ix_exam_questions_row_id "
               "ON exam_questions (row_id)")
    if not _has_constraint("exam_questions_row_id_fkey"):
        op.create_foreign_key("exam_questions_row_id_fkey", "exam_questions", "exam_rows",
                              ["row_id"], ["id"], ondelete="CASCADE")

    bind.execute(sa.text(
        "UPDATE exams SET form_id = NULL WHERE form_id IS NOT NULL "
        "AND form_id NOT IN (SELECT id FROM registration_forms)"))
    if not _has_constraint("exams_form_id_fkey"):
        op.create_foreign_key("exams_form_id_fkey", "exams", "registration_forms",
                              ["form_id"], ["id"], ondelete="SET NULL")

    # -- one type for a column, everywhere --------------------------------- #
    # Only the columns the old patch list had converted on some installations
    # and not others. The rest are json on every database, which is consistent
    # and therefore not a problem; rewriting them would be churn, and jsonb does
    # not preserve the key order that a stored form answer is displayed in.
    for table, column, default in (
        ("exam_rows", "tags", "'[]'::jsonb"),
        ("exams", "pool_counts", "'{}'::jsonb"),
        ("questions", "allowed_languages", "'[]'::jsonb"),
        ("questions", "starters", "'{}'::jsonb"),
    ):
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {column} "
                   f"TYPE JSONB USING {column}::jsonb")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {column} SET DEFAULT {default}")

    # Filtering the bank by tag is a containment query. Without this it reads
    # every question; with it, an index scan.
    op.execute("CREATE INDEX IF NOT EXISTS ix_questions_tags "
               "ON questions USING gin (tags)")

    # -- one width for the level column ------------------------------------ #
    # The old list widened it to 16 characters in order to fit "ADVANCED" where
    # "MEDIUM" had been the longest, and never narrowed it again. The models
    # size it from the longest name, so a database built from them has 8 and a
    # patched one has 16 — the same column, two shapes.
    bind.execute(sa.text("UPDATE questions SET difficulty = 'BASIC' WHERE difficulty = 'EASY'"))
    bind.execute(sa.text("UPDATE questions SET difficulty = 'ADVANCED' WHERE difficulty = 'HARD'"))
    op.execute("ALTER TABLE questions ALTER COLUMN difficulty TYPE VARCHAR(8)")

    # -- the module column, which tags replaced ---------------------------- #
    if _has_column("questions", "module"):
        # Anything still labelled with a module becomes a tag, so no question
        # loses what it was about. Only then is the column dropped.
        bind.execute(sa.text(
            "UPDATE questions SET tags = tags || to_jsonb(ARRAY[lower(module)]) "
            "WHERE module IS NOT NULL AND module <> '' "
            "AND NOT (tags ? lower(module))"))
        op.execute("DROP INDEX IF EXISTS ix_questions_module")
        op.drop_column("questions", "module")


def downgrade() -> None:
    op.execute("ALTER TABLE questions ALTER COLUMN difficulty TYPE VARCHAR(16)")
    op.add_column("questions", sa.Column("module", sa.String(length=64), nullable=True))
    op.execute("CREATE INDEX IF NOT EXISTS ix_questions_module ON questions (module)")
    op.execute("DROP INDEX IF EXISTS ix_questions_tags")
    if _has_constraint("exams_form_id_fkey"):
        op.drop_constraint("exams_form_id_fkey", "exams", type_="foreignkey")
    if _has_constraint("exam_questions_row_id_fkey"):
        op.drop_constraint("exam_questions_row_id_fkey", "exam_questions", type_="foreignkey")
    op.execute("DROP INDEX IF EXISTS ix_exam_questions_row_id")
