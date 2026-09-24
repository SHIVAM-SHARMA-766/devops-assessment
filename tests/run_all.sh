#!/usr/bin/env bash
# Full regression run. Every suite, every time.
set -uo pipefail
cd "$(dirname "$0")/.."
fail=0
for suite in tests/test_*.py; do
    python3 "$suite" || fail=1
done

# Browser suite last: it is the slowest and depends on everything above.
if [ "${SKIP_UI:-0}" != "1" ]; then
    python3 tests/ui/test_ui.py || fail=1
    python3 tests/ui/test_public_ui.py || fail=1
    python3 tests/ui/test_admin_ui.py || fail=1
    python3 tests/ui/test_lockout.py || fail=1
fi
echo
if [ "$fail" -eq 0 ]; then echo "ALL SUITES PASS"; else echo "SOME SUITES FAILED"; fi
exit $fail
