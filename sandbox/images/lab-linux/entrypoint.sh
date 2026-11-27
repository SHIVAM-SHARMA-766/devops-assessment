#!/bin/bash
# Runs as root only long enough to plant the flag, then drops privileges.
set -euo pipefail

# Warm-pool mode. The container boots now but holds no flag and starts no shell
# until it is claimed for a specific candidate. The worker drops the claim into
# /run/claim — root-only tmpfs — with `docker exec` as root: the flag first,
# then a `ready` marker last, so this loop never reads a half-written claim.
# Until that marker appears there is no flag anywhere in the container and ttyd
# is not running, so an unclaimed warm container exposes nothing a candidate
# could reach. Once claimed it is indistinguishable from a cold-started lab: the
# same planting, the same privilege drop, below.
if [ "${LAB_WARM:-0}" = "1" ]; then
    claim=/run/claim
    install -d -m 0700 "$claim"
    while [ ! -e "$claim/ready" ]; do sleep 0.1; done
    # Exported, so the question's setup script — a child process — sees the flag,
    # exactly as it would have through the container's environment on a cold start.
    export EXAM_FLAG="$(cat "$claim/flag")"
    if [ -s "$claim/setup_b64" ]; then
        export LAB_SETUP_B64="$(cat "$claim/setup_b64")"
    fi
    rm -rf "$claim"
fi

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
# replaces PID 1, so /proc/1/environ will not hold it either. LAB_WARM goes too,
# so nothing hints at how the machine was provisioned.
unset EXAM_FLAG LAB_SETUP_B64 LAB_WARM

# No --credential: this container publishes no port and is only reachable
# through the API's authenticated WebSocket proxy.
exec runuser -u candidate -- /usr/local/bin/ttyd \
    --port 7681 \
    --writable \
    --max-clients 2 \
    --terminal-type xterm-256color \
    --client-option disableLeaveAlert=true \
    bash --login
