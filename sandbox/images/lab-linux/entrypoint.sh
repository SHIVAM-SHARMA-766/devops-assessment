#!/bin/bash
# Runs as root only long enough to plant the flag, then drops privileges.
set -euo pipefail

: "${EXAM_FLAG:?EXAM_FLAG not set - refusing to start a lab with no flag}"

# The question's own setup, when it has one.
#
# Arrives base64 in an environment variable because the root filesystem is
# read-only and a bind mount would resolve on the worker's host, not in here.
# It is written to /run, which is tmpfs and root-only, run as root, and then
# deleted: it plants the answer, so the candidate must never read it.
if [ -n "${LAB_SETUP_B64:-}" ]; then
    printf %s "$LAB_SETUP_B64" | base64 -d > /run/lab-setup.sh
    chmod 0700 /run/lab-setup.sh
    bash /run/lab-setup.sh
    rm -f /run/lab-setup.sh
elif [ -x /opt/lab/setup.sh ]; then
    /opt/lab/setup.sh
fi

# Without this the candidate types `env` and the task is over. The exec below
# replaces PID 1, so /proc/1/environ will not hold it either.
unset EXAM_FLAG LAB_SETUP_B64

# No --credential: this container publishes no port and is only reachable
# through the API's authenticated WebSocket proxy.
exec runuser -u candidate -- /usr/local/bin/ttyd \
    --port 7681 \
    --writable \
    --max-clients 2 \
    --terminal-type xterm-256color \
    --client-option disableLeaveAlert=true \
    bash --login
