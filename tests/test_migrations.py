#!/usr/bin/env python3
"""The schema is migrated, and the migrations match the models.

The schema used to be a list of `ALTER TABLE ... IF NOT EXISTS` replayed on
every boot. It could add a column and nothing else — no renames, no type
changes, no backfills, no way back, and no record of what any given database had
had done to it.

Three things have to hold now, and each of them is a way this could go wrong
quietly rather than loudly:

  * a database that already exists is brought level and stamped, not clobbered;
  * an empty one gets exactly the same schema from the migrations alone;
  * the migrations and the models say the same thing — the classic failure is a
    model changed and the migration forgotten, which works on the developer's
    machine and fails on the next deployment.
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run

SCRATCH = "migration_check"


def compose(*args: str, database: str | None = None) -> subprocess.CompletedProcess:
    cmd = ["docker", "compose", "exec", "-T"]
    if database:
        cmd += ["-e", f"DATABASE_URL={url(database)}"]
    return subprocess.run(cmd + list(args), capture_output=True, text=True, timeout=300)


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def password() -> str:
    """Read from the .env beside the compose file, not from a path on one laptop."""
    if os.environ.get("POSTGRES_PASSWORD"):
        return os.environ["POSTGRES_PASSWORD"]
    try:
        with open(os.path.join(ROOT, ".env")) as handle:
            for line in handle:
                if line.startswith("POSTGRES_PASSWORD="):
                    return line.split("=", 1)[1].strip()
    except FileNotFoundError:
        pass
    return "assessment"


def url(database: str) -> str:
    return f"postgresql+psycopg://assessment:{password()}@db:5432/{database}"


def psql(sql: str, database: str = "assessment") -> str:
    r = subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "psql", "-U", "assessment",
         "-d", database, "-tAc", sql],
        capture_output=True, text=True, timeout=120)
    return r.stdout.strip()


def columns(database: str) -> set[str]:
    rows = psql("SELECT table_name || '.' || column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' ORDER BY 1", database)
    return {line for line in rows.splitlines() if line}


def main():
    """Alembic owns the schema, and it agrees with the models"""
    a = admin()

    section("the running database is migrated, and says so")
    health = a.get("/health").json()
    check("health reports the revision it is on", bool(health.get("schema")), True)
    check("which is a revision that exists in the repository",
          health["schema"] in psql("SELECT version_num FROM alembic_version"), True)
    check("there is exactly one row saying so",
          psql("SELECT count(*) FROM alembic_version"), "1")

    section("the migrations and the models agree")
    # The failure this catches: a column added to a model and no migration
    # written for it. It works on the machine where the table was created and
    # is missing everywhere else.
    r = compose("api", "alembic", "check")
    check("alembic finds nothing the models have that the migrations do not",
          "No new upgrade operations detected" in (r.stdout + r.stderr), True)

    section("an empty database gets the whole schema from migrations alone")
    psql(f'DROP DATABASE IF EXISTS {SCRATCH}', "postgres")
    psql(f'CREATE DATABASE {SCRATCH} OWNER assessment', "postgres")
    r = compose("api", "python3", "-c", "from app.main import bootstrap; bootstrap()",
                database=SCRATCH)
    check("bootstrapping a new installation succeeds", r.returncode, 0)
    check("it lands on the same revision as the running one",
          psql("SELECT version_num FROM alembic_version", SCRATCH), health["schema"])
    check("with every column the running database has",
          columns(SCRATCH) == columns("assessment"), True)
    check("and an administrator to sign in as",
          psql("SELECT count(*) FROM users WHERE role = 'ADMIN'", SCRATCH) != "0", True)

    section("a database from before migrations is caught up, not clobbered")
    # An older deployment has the shape of the baseline and nothing after it.
    # Built by migrating to the baseline and stopping, rather than by dropping
    # the handful of things added since: that list grows with every migration,
    # and a simulation that falls behind it tests the wrong thing.
    psql(f'DROP DATABASE IF EXISTS {SCRATCH}', "postgres")
    psql(f'CREATE DATABASE {SCRATCH} OWNER assessment', "postgres")
    compose("api", "alembic", "upgrade", "0001_initial", database=SCRATCH)
    psql("INSERT INTO users (email, full_name, password_hash, role, is_active, created_at) "
         "VALUES ('keep-me@example.com', 'Keep Me', 'x', 'CANDIDATE', true, now())", SCRATCH)
    psql("ALTER TABLE questions DROP COLUMN snippet", SCRATCH)
    psql("DROP TABLE alembic_version", SCRATCH)
    check("it has the baseline's tables", "questions.id" in columns(SCRATCH), True)
    check("but not what came after", "questions.subject_id" in columns(SCRATCH), False)
    check("nor a column the old patch list used to add",
          "questions.snippet" in columns(SCRATCH), False)
    check("and nothing says which revision it is on",
          "alembic_version.version_num" in columns(SCRATCH), False)

    r = compose("api", "python3", "-c", "from app.main import bootstrap; bootstrap()",
                database=SCRATCH)
    check("starting against it succeeds", r.returncode, 0)
    check("the catch-up puts back what it was missing",
          "questions.snippet" in columns(SCRATCH), True)
    check("and the migrations since the baseline are applied",
          "questions.subject_id" in columns(SCRATCH), True)
    check("it ends up on the same revision as the running database",
          psql("SELECT version_num FROM alembic_version", SCRATCH), health["schema"])
    check("and nothing in it was destroyed",
          psql("SELECT full_name FROM users WHERE email = 'keep-me@example.com'", SCRATCH),
          "Keep Me")

    section("running it again changes nothing")
    before = columns(SCRATCH)
    r = compose("api", "python3", "-c", "from app.main import bootstrap; bootstrap()",
                database=SCRATCH)
    check("a second start is a no-op", r.returncode, 0)
    check("the schema is untouched", columns(SCRATCH) == before, True)
    check("and there is still one administrator, not two",
          psql("SELECT count(*) FROM users WHERE role = 'ADMIN'", SCRATCH), "1")

    psql(f'DROP DATABASE IF EXISTS {SCRATCH}', "postgres")
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
