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
