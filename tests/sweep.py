"""Remove whatever a suite created, by id watermark.

Every suite makes exams, questions, candidates and sandbox environments as it
goes. Rather than marking each one, note the highest id that exists before the
suite runs and delete anything above it afterwards: precise, and it cannot
touch data that was already here.

This lives in the harness rather than only in run_all.sh because a single suite
is run on its own far more often than the whole set is, and a suite that only
cleans up when someone happens to run it through the wrapper does not clean up.
"""
from __future__ import annotations

import subprocess

TABLES = [
    ("exams", "exams"),
    ("questions", "questions"),
    ("users", "users"),
    ("question_environments", "question_environments"),
    ("registration_forms", "registration_forms"),
]

_PSQL = ["docker", "compose", "exec", "-T", "db",
         "psql", "-U", "assessment", "-d", "assessment", "-tAc"]


def _sql(statement: str) -> str:
    try:
        out = subprocess.run(_PSQL + [statement], capture_output=True, text=True,
                             timeout=60, cwd=_repo())
    except Exception:
        return ""
    return out.stdout.strip()


def _repo() -> str:
    import os
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def snapshot() -> dict[str, int] | None:
    """Highest id per table right now, or None if the database is unreachable.

    Unreachable is not a failure: the suite itself will fail loudly enough if
    the stack is down, and a sweep that cannot read is a sweep that must not
    delete.
    """
    marks: dict[str, int] = {}
    for key, table in TABLES:
        value = _sql(f"SELECT COALESCE(MAX(id),0) FROM {table}")
        if not value.isdigit():
            return None
        marks[key] = int(value)
    return marks


def sweep(before: dict[str, int] | None) -> None:
    """Delete everything created since the snapshot."""
    if not before:
        return

    # Sandbox containers first: they outlive the rows that point at them.
    try:
        ids = subprocess.run(["docker", "ps", "-aq", "--filter", "label=assessment=sandbox"],
                             capture_output=True, text=True, timeout=30).stdout.split()
        if ids:
            subprocess.run(["docker", "rm", "-f", *ids], capture_output=True, timeout=120)
    except Exception:
        pass

    _sql(
        "BEGIN;"
        f"DELETE FROM exams WHERE id > {before['exams']};"
        f"DELETE FROM questions WHERE id > {before['questions']};"
        f"DELETE FROM question_environments WHERE id > {before['question_environments']};"
        f"DELETE FROM users WHERE id > {before['users']} AND role <> 'ADMIN';"
        f"DELETE FROM registration_forms WHERE id > {before['registration_forms']};"
        "COMMIT;"
    )


def leftovers(before: dict[str, int] | None) -> str:
    if not before:
        return ""
    return _sql(
        "SELECT 'exams=' || (SELECT count(*) FROM exams WHERE id > "
        f"{before['exams']}) || ' questions=' || (SELECT count(*) FROM questions WHERE id > "
        f"{before['questions']}) || ' candidates=' || (SELECT count(*) FROM users WHERE id > "
        f"{before['users']} AND role <> 'ADMIN')"
    )
