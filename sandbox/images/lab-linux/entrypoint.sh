#!/bin/bash
# Runs as root only long enough to plant the flag, then drops privileges.
set -euo pipefail

: "${EXAM_FLAG:?EXAM_FLAG not set - refusing to start a lab with no flag}"

[ -x /opt/lab/setup.sh ] && /opt/lab/setup.sh

# Without this the candidate types `env` and the task is over. The exec below
# replaces PID 1, so /proc/1/environ will not hold it either.
unset EXAM_FLAG

# No --credential: this container publishes no port and is only reachable
# through the API's authenticated WebSocket proxy.
exec runuser -u candidate -- /usr/local/bin/ttyd \
    --port 7681 \
    --writable \
    --max-clients 2 \
    --terminal-type xterm-256color \
    --client-option disableLeaveAlert=true \
    bash --login
