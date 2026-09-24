#!/usr/bin/env bash
# Wipe exam data: every exam, question, candidate, attempt and audit entry.
#
# Administrator accounts survive, so you are not locked out of your own
# platform. Everything else goes, including the sandbox containers that
# belonged to attempts being deleted.
#
# Destructive and irreversible. Requires --yes so it cannot be run by reflex.
#
#   ./scripts/reset_data.sh --yes
#   ./scripts/reset_data.sh --yes --keep-bank   (keep questions and environments)
set -euo pipefail
cd "$(dirname "$0")/.."

CONFIRMED=0
KEEP_BANK=0
for arg in "$@"; do
    case "$arg" in
        --yes) CONFIRMED=1 ;;
        --keep-bank) KEEP_BANK=1 ;;
        *) echo "unknown option: $arg" >&2; exit 2 ;;
    esac
done

if [ "$CONFIRMED" -ne 1 ]; then
    cat >&2 <<'USAGE'
This deletes every exam, candidate, attempt and audit record.
Administrator accounts are kept. There is no undo.

Re-run with --yes to proceed, or --yes --keep-bank to keep the question bank.
USAGE
    exit 1
fi

echo "== before =="
docker compose exec -T db psql -U assessment -d assessment -tAc "
SELECT 'exams=' || (SELECT count(*) FROM exams)
    || ' questions=' || (SELECT count(*) FROM questions)
    || ' candidates=' || (SELECT count(*) FROM users WHERE role <> 'ADMIN')
    || ' attempts=' || (SELECT count(*) FROM exam_attempts);"

# Sandbox containers outlive the database rows that point at them, so they are
# removed first — otherwise they linger until the worker's next sweep and hold
# memory for attempts that no longer exist.
ids=$(docker ps -aq --filter "label=assessment=sandbox" || true)
if [ -n "$ids" ]; then
    # shellcheck disable=SC2086
    docker rm -f $ids >/dev/null
    echo "removed $(echo "$ids" | wc -l) sandbox container(s)"
fi

# TRUNCATE ... CASCADE reaches every child table, so attempts, answers,
# events, jobs and reviews go with their parents rather than being listed here
# and drifting out of date as the schema grows.
if [ "$KEEP_BANK" -eq 1 ]; then
    TABLES="exams"
else
    TABLES="exams, questions, question_environments"
fi

docker compose exec -T db psql -U assessment -d assessment -v ON_ERROR_STOP=1 <<SQL
BEGIN;
TRUNCATE ${TABLES} RESTART IDENTITY CASCADE;
-- Not TRUNCATE: administrators must survive, so this one is selective.
DELETE FROM users WHERE role <> 'ADMIN';
TRUNCATE audit_logs RESTART IDENTITY;
COMMIT;
SQL

echo "== after =="
docker compose exec -T db psql -U assessment -d assessment -tAc "
SELECT 'exams=' || (SELECT count(*) FROM exams)
    || ' questions=' || (SELECT count(*) FROM questions)
    || ' candidates=' || (SELECT count(*) FROM users WHERE role <> 'ADMIN')
    || ' attempts=' || (SELECT count(*) FROM exam_attempts)
    || ' admins=' || (SELECT count(*) FROM users WHERE role = 'ADMIN');"

echo
echo "Done. Seed a fresh demo exam with:  python3 scripts/seed_demo.py"
