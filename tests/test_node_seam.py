"""The multi-node routing seam (docs/adr-0001), while there is still one node.

The whole value of the seam is that the remote branch is correct the day a
second node appears — which is exactly the branch a single-node deployment never
exercises, so it is the branch most likely to rot unnoticed. This forces all
three cases of the terminal router inside the api container (where the backend
and its settings live), so a change that breaks remote routing fails here rather
than in production the first time a second node is switched on.
"""
from __future__ import annotations

import subprocess

from runner import check, report, run, section

# Run the three branches of terminal_upstream inside the api container and print
# one line per case for this suite to read back.
PROBE = r'''
from app.main import terminal_upstream
from app.config import settings
print("LOCAL", terminal_upstream("local", "cont"))
print("REMOTE_NOEDGE", terminal_upstream("node2", "cont"))
settings.node_terminal_edges = {"node2": "ws://node2-edge:9000"}
print("REMOTE_EDGE", terminal_upstream("node2", "cont"))
settings.node_terminal_edges = {}
'''


def _api_probe() -> dict[str, str]:
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "api", "python", "-c", PROBE],
        capture_output=True, text=True)
    result = {}
    for line in out.stdout.splitlines():
        key, _, val = line.partition(" ")
        result[key] = val.strip()
    return result


def _db(sql: str) -> str:
    return subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "psql", "-U", "assessment",
         "-d", "assessment", "-tAc", sql],
        capture_output=True, text=True).stdout.strip()


def main() -> None:
    section("the session remembers its node")
    col = _db("SELECT is_nullable FROM information_schema.columns "
              "WHERE table_name='sandbox_sessions' AND column_name='node_id'")
    check("sandbox_sessions has a node_id column", col in ("NO", "YES"), True)
    check("and it is NOT NULL, so every lab names its node", col, "NO")

    section("the terminal routes by that node")
    r = _api_probe()
    if not check("the router is reachable in the api", bool(r), True):
        return
    check("a local lab connects straight to its container, as before",
          r.get("LOCAL"), "ws://cont:7681/ws")
    check("a lab on a node with no edge is refused, not left hanging",
          r.get("REMOTE_NOEDGE"), "None")
    check("a lab on another node is routed to that node's forwarder",
          r.get("REMOTE_EDGE"), "ws://node2-edge:9000/ws/cont")


if __name__ == "__main__":
    import sys
    code = run(main)
    sys.exit(report("Node seam: a lab names its node and the terminal follows") or code)
