#!/usr/bin/env bash
# Firewall the sandbox bridge. Run once on each host, as root, before any
# candidate connects. Idempotent.
#
# Docker puts every container on the sandbox bridge in the same broadcast
# domain, so "internal: true" alone stops them leaving the host but does NOT
# stop them reaching each other, or the API, which also sits on that bridge.
# These rules invert that: the API may open connections to a sandbox, replies
# flow back, and a sandbox may open nothing at all.
set -euo pipefail

NETWORK="${SANDBOX_NETWORK:-assessment_sandbox}"
API_IP="${API_SANDBOX_IP:-172.31.255.10}"

ID=$(docker network inspect -f '{{.Id}}' "$NETWORK") || {
    echo "network $NETWORK not found; start the stack first" >&2; exit 1; }
BR="br-${ID:0:12}"
echo "sandbox bridge: $BR   api: $API_IP"

# Bridged traffic must reach iptables at all.
#
# Two containers on the same bridge talk to each other at layer 2, and unless
# br_netfilter is loaded with bridge-nf-call-iptables on, those packets never
# enter the FORWARD chain — so every rule below is applied, printed, and does
# nothing. A lab could then open a connection to the API on the shared sandbox
# bridge. Dev machines usually have the module loaded already by something else,
# which is exactly why this has to be asserted rather than assumed.
# The header says to run this as root; it is also run through sudo by hand, and
# a minimal root image may not have sudo at all.
as_root() { if [ "$(id -u)" = 0 ]; then "$@"; else sudo "$@"; fi; }

if [ ! -e /proc/sys/net/bridge/bridge-nf-call-iptables ]; then
    echo "loading br_netfilter (bridged packets are not filtered without it)"
    as_root modprobe br_netfilter
fi
for knob in bridge-nf-call-iptables bridge-nf-call-ip6tables; do
    as_root sysctl -qw "net.bridge.$knob=1"
done
# Survive a reboot: an exam host that comes back up unfiltered is worse than one
# that never came up.
echo br_netfilter | as_root tee /etc/modules-load.d/br_netfilter.conf >/dev/null
printf 'net.bridge.bridge-nf-call-iptables = 1\nnet.bridge.bridge-nf-call-ip6tables = 1\n' \
    | as_root tee /etc/sysctl.d/99-docker-bridge-filter.conf >/dev/null

if [ "$(cat /proc/sys/net/bridge/bridge-nf-call-iptables)" != "1" ]; then
    echo "bridge-nf-call-iptables is still off; sandbox rules would not bite" >&2
    exit 1
fi

# Applied from a throwaway privileged container sharing the host network
# namespace, so operating the platform never requires host root, only the
# Docker access the deploy already has.
docker run --rm --network host --cap-add NET_ADMIN --cap-add NET_RAW \
    -e BR="$BR" -e API_IP="$API_IP" \
    alpine:3.20 sh -eu -c '
        apk add --no-cache iptables >/dev/null 2>&1

        # Remove any previous copy so re-running does not stack duplicates.
        while iptables -D DOCKER-USER -i "$BR" -j DROP 2>/dev/null; do :; done
        while iptables -D DOCKER-USER -i "$BR" -m conntrack \
              --ctstate ESTABLISHED,RELATED -j RETURN 2>/dev/null; do :; done
        while iptables -D DOCKER-USER -i "$BR" -s "$API_IP" -j RETURN 2>/dev/null; do :; done

        # Inserted bottom-up, so the order ends up: api allowed, replies
        # allowed, everything else from a sandbox dropped.
        iptables -I DOCKER-USER -i "$BR" -j DROP
        iptables -I DOCKER-USER -i "$BR" -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
        iptables -I DOCKER-USER -i "$BR" -s "$API_IP" -j RETURN

        echo "applied:"
        iptables -S DOCKER-USER | sed "s/^/  /"
    '
