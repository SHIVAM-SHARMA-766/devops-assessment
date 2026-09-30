"""Schema migrations, run by the application at startup.

The schema used to be a list of `ALTER TABLE ... IF NOT EXISTS` statements
replayed on every boot. That works exactly once: it can add a column, but it
cannot rename one, change a type, backfill a value or be undone, and there is no
record of what a given database has had done to it. It said so in its own
comment, and this is the replacement.

Alembic now owns the schema. `versions/0001_initial` is the whole of it as it
stood when migrations were introduced; everything after that is a real revision
with an upgrade and a downgrade.

Three states have to be handled, because databases already exist:

  * **Empty** — a fresh checkout, or a test host. `upgrade head` creates
    everything.
  * **Already migrated** — `alembic_version` is there. `upgrade head` applies
    whatever is new and does nothing otherwise.
  * **Older than migrations** — tables, no `alembic_version`. This is the
    interesting one: the patches below are replayed once to bring it level with
    the baseline, it is stamped, and from then on it is an ordinary migrated
    database. That is the only thing they are for now, and nothing should be
    added to them.
"""

from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

log = logging.getLogger("migrate")

BASELINE = "0001_initial"
ROOT = Path(__file__).resolve().parent.parent          # /srv, where alembic.ini lives

# Any stable arbitrary number; it only has to be the same in every process.
# uvicorn starts several workers and they would otherwise race to create the
# same tables, which fails noisily.
MIGRATION_LOCK = 8_140_233

# The additive patches that used to run on every boot. They are kept for one
# purpose: a database created before migrations existed has the tables but not
# every column, and these are what the old code would have applied to it. They
# run once, immediately before that database is stamped with the baseline, and
# never again. Do not add to this list — write a migration.
PRE_ALEMBIC_PATCHES = [
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS registration_open BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS registration_code VARCHAR(64)",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS hint TEXT",
    "ALTER TABLE exam_attempts ADD COLUMN IF NOT EXISTS feedback_rating INTEGER",
    "ALTER TABLE exam_attempts ADD COLUMN IF NOT EXISTS feedback_comment TEXT",
    "ALTER TABLE exam_attempts ADD COLUMN IF NOT EXISTS feedback_at TIMESTAMPTZ",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS candidate_id VARCHAR(32)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_candidate_id ON users (candidate_id)",
    "ALTER TABLE exam_candidates ADD COLUMN IF NOT EXISTS acknowledged_at TIMESTAMPTZ",
    "ALTER TABLE exam_candidates ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_exams_registration_code "
    "ON exams (registration_code)",
    # module is replaced by tags. The column is left in place and made
    # nullable rather than dropped, so an existing deployment keeps its data
    # while the application stops writing to it.
    "ALTER TABLE questions ALTER COLUMN module DROP NOT NULL",
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS pool_counts JSONB NOT NULL DEFAULT '{}'::jsonb",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS allowed_languages JSONB "
    "NOT NULL DEFAULT '[]'::jsonb",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS starters JSONB "
    "NOT NULL DEFAULT '{}'::jsonb",
    # Levels renamed to read the way people describe them out loud. The column
    # has to be widened first: SQLAlchemy sizes a non-native Enum to its longest
    # member, and "ADVANCED" does not fit the six characters "MEDIUM" needed.
    "ALTER TABLE questions ALTER COLUMN difficulty TYPE VARCHAR(16)",
    "UPDATE questions SET difficulty = 'BASIC' WHERE difficulty = 'EASY'",
    "UPDATE questions SET difficulty = 'ADVANCED' WHERE difficulty = 'HARD'",
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS negative_marking BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS form_id INTEGER",
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS freshness_exams INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS restrict_to_window BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS skip_retaker_seen BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE exam_questions ADD COLUMN IF NOT EXISTS row_id INTEGER",
    # Tags are filtered by containment. As plain json that operator does not
    # exist in Postgres and the bank's tag filter answered every request with
    # a 500; as jsonb it is native and indexable.
    "ALTER TABLE questions ALTER COLUMN tags TYPE JSONB USING tags::jsonb",
    "CREATE INDEX IF NOT EXISTS ix_questions_tags ON questions USING gin (tags)",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS negative_percent DOUBLE PRECISION",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS expected_time_minutes INTEGER",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS explanation TEXT",
    "ALTER TABLE mail_settings ADD COLUMN IF NOT EXISTS site_url VARCHAR(255)",
    "ALTER TABLE mail_settings ADD COLUMN IF NOT EXISTS provider VARCHAR(32) NOT NULL DEFAULT 'custom'",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS ignore_trailing_slash BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS max_answer_length INTEGER",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS review_unmatched BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS shuffle_options BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS pin_last_option BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS is_draft BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS collapse_whitespace BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS input_format TEXT",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS output_format TEXT",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS constraints TEXT",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS time_limit_ms INTEGER",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS memory_mb INTEGER",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS language_multipliers JSON NOT NULL DEFAULT '{}'",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS compare_mode VARCHAR(16) NOT NULL DEFAULT 'trim'",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS checker_code TEXT",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS partial_scoring BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS reference_language VARCHAR(32)",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS snippet TEXT",
    # Exam codes are matched case-insensitively by folding both sides to upper
    # case, which only works if what is stored is already folded.
    "UPDATE exams SET registration_code = UPPER(registration_code) "
    "WHERE registration_code IS NOT NULL AND registration_code <> UPPER(registration_code)",
]


def config(connection=None) -> Config:
    """Alembic's configuration, pointed at the directory that ships with the app."""
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    if connection is not None:
        # Run inside the connection we already hold, so the advisory lock that
        # serialises startup actually covers the migration.
        cfg.attributes["connection"] = connection
    return cfg


def _state(connection) -> tuple[bool, str | None]:
    """(does this database have our tables, which revision is it stamped with)."""
    tables = set(inspect(connection).get_table_names())
    stamped = MigrationContext.configure(connection).get_current_revision()
    return bool(tables - {"alembic_version"}), stamped


def _catch_up(connection) -> None:
    """Bring a database from before migrations up to the baseline.

    Each statement runs on its own, because Postgres aborts a transaction on the
    first error and one bad patch used to silently skip every later one.
    """
    log.info("database predates migrations: applying %d catch-up statements",
             len(PRE_ALEMBIC_PATCHES))
    for statement in PRE_ALEMBIC_PATCHES:
        try:
            with connection.begin_nested():
                connection.execute(text(statement))
        except Exception as exc:                        # noqa: BLE001
            log.error("catch-up statement failed: %s -- %s", statement, exc)


def upgrade(engine: Engine) -> None:
    """Bring the database to the latest revision, whatever state it is in."""
    with engine.connect() as connection:
        connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": MIGRATION_LOCK})
        try:
            populated, stamped = _state(connection)
            if stamped is None and populated:
                _catch_up(connection)
                connection.commit()
                command.stamp(config(connection), BASELINE)
                connection.commit()
                log.info("stamped existing database at %s", BASELINE)
            command.upgrade(config(connection), "head")
            connection.commit()
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK})
            connection.commit()


def current(engine: Engine) -> str | None:
    """Which revision this database is on. Used by the health endpoint."""
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()
