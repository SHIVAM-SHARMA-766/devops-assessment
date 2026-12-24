#!/usr/bin/env bash
# Full regression run. Every suite, every time.
set -uo pipefail
cd "$(dirname "$0")/.."
fail=0

# The suites create exams, questions and candidates as they go. Rather than
# marking each one, note the highest id that exists now and delete anything
# above it afterwards — precise, and it cannot touch data that was already here.
psql() { docker compose exec -T db psql -U assessment -d assessment -tAc "$1"; }
# Never on a machine where real candidates are registered for a live exam: the
# cleanup below deletes by id, and a registration made while the suites run
# would go with it.
LIVE=$(psql "SELECT count(*) FROM exam_candidates ec JOIN exams e ON e.id = ec.exam_id
             WHERE e.status = 'LIVE'")
if [ "${LIVE:-0}" != "0" ] && [ "${ALLOW_ON_LIVE:-0}" != "1" ]; then
    echo "REFUSING TO RUN: $LIVE candidate(s) are registered on a live exam on this host."
    echo "Run the suites elsewhere, or set ALLOW_ON_LIVE=1 if this database is disposable."
    exit 1
fi

BEFORE_EXAM=$(psql "SELECT COALESCE(MAX(id),0) FROM exams")
BEFORE_QUESTION=$(psql "SELECT COALESCE(MAX(id),0) FROM questions")
BEFORE_USER=$(psql "SELECT COALESCE(MAX(id),0) FROM users")
BEFORE_ENV=$(psql "SELECT COALESCE(MAX(id),0) FROM question_environments")
BEFORE_MAIL=$(psql "SELECT COALESCE(MAX(id),0) FROM email_log")
BEFORE_SUBJECT=$(psql "SELECT COALESCE(MAX(id),0) FROM subjects")
BEFORE_IMAGE=$(psql "SELECT COALESCE(MAX(id),0) FROM question_images")

cleanup() {
    if [ "${KEEP_TEST_DATA:-0}" = "1" ]; then
        echo; echo "Test data kept (KEEP_TEST_DATA=1)."
        return
    fi
    echo
    echo "Removing what the suites created…"
    # Sandbox containers first: they outlive the rows that point at them.
    ids=$(docker ps -aq --filter "label=assessment=sandbox" || true)
    # shellcheck disable=SC2086
    [ -n "$ids" ] && docker rm -f $ids >/dev/null 2>&1
    docker compose exec -T db psql -U assessment -d assessment -q >/dev/null <<SQL
BEGIN;
DELETE FROM exams WHERE id > ${BEFORE_EXAM};
DELETE FROM questions WHERE id > ${BEFORE_QUESTION};
DELETE FROM question_environments WHERE id > ${BEFORE_ENV};
DELETE FROM users WHERE id > ${BEFORE_USER} AND role <> 'ADMIN';
DELETE FROM email_log WHERE id > ${BEFORE_MAIL};
DELETE FROM subjects WHERE id > ${BEFORE_SUBJECT};
DELETE FROM question_images WHERE id > ${BEFORE_IMAGE};
DELETE FROM audit_logs WHERE id > 0 AND actor_id IS NULL;
COMMIT;
SQL
    psql "SELECT 'left behind: exams=' || (SELECT count(*) FROM exams WHERE id > ${BEFORE_EXAM})
       || ' subjects=' || (SELECT count(*) FROM subjects WHERE id > ${BEFORE_SUBJECT})
       || ' questions=' || (SELECT count(*) FROM questions WHERE id > ${BEFORE_QUESTION})
       || ' candidates=' || (SELECT count(*) FROM users WHERE id > ${BEFORE_USER} AND role <> 'ADMIN')"
}
trap cleanup EXIT
failed=()
for suite in tests/test_*.py; do
    python3 "$suite" || { fail=1; failed+=("$suite"); }
done

# Browser suite last: it is the slowest and depends on everything above.
if [ "${SKIP_UI:-0}" != "1" ]; then
    for suite in tests/ui/test_ui.py tests/ui/test_public_ui.py \
                 tests/ui/test_admin_ui.py tests/ui/test_lockout.py \
                 tests/ui/test_timeup.py tests/ui/test_offline_save.py \
                 tests/ui/test_short_answer_enter.py \
                 tests/ui/test_modal_scroll_hint.py \
                 tests/ui/test_terminal_reconnect.py tests/ui/test_code_reset.py \
                 tests/ui/test_proctor_ui.py tests/ui/test_proctor_insecure.py \
                 tests/ui/test_proctor_refuse_copy.py \
                 tests/ui/test_monitor_message_panel.py \
                 tests/ui/test_monitor_watch_escape.py \
                 tests/ui/test_monitor_wall_attention.py \
                 tests/ui/test_monitor_empty.py \
                 tests/ui/test_monitor_idle.py \
                 tests/ui/test_candidate_add_exam.py \
                 tests/ui/test_registration_card.py \
                 tests/ui/test_wizard_publish_flush.py \
                 tests/ui/test_wizard_review_checks.py \
                 tests/ui/test_close_confirm.py \
                 tests/ui/test_row_remove_guard.py \
                 tests/ui/test_remove_candidate_guard.py \
                 tests/ui/test_delete_exam_live_guard.py \
                 tests/ui/test_question_editor_lock.py \
                 tests/ui/test_question_editor_shortcuts.py \
                 tests/ui/test_code_reference_language.py \
                 tests/ui/test_instructions_autosubmit.py \
                 tests/ui/test_review_override_bounds.py \
                 tests/ui/test_review_bulk_partial.py \
                 tests/ui/test_results_filter_stats.py \
                 tests/ui/test_audit_detail.py tests/ui/test_ux.py; do
        python3 "$suite" || { fail=1; failed+=("$suite"); }
    done
fi
echo
if [ "$fail" -eq 0 ]; then
    echo "ALL SUITES PASS"
else
    # Naming them matters: a suite that cannot import something does not fail a
    # check, it never runs at all, and "some suites failed" reads the same
    # either way.
    echo "SOME SUITES FAILED:"
    printf '  %s\n' "${failed[@]}"
fi
exit $fail
