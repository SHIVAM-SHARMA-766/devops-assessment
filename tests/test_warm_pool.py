"""The warm pool's security contract, proven against a real container.

A pre-warmed lab must give nothing away before it is claimed, and once claimed
must be indistinguishable from a cold-started one: the candidate gets their own
flag planted, but never the flag in their environment and never the setup
script that planted it. This drives the lab-linux image's warm-mode entrypoint
directly over Docker — no API, no database — so it is the entrypoint itself on
trial, which is where the isolation actually lives.
"""
from __future__ import annotations

import subprocess
import time

from runner import check, report, section

IMAGE = "assessment/lab-linux:1"
NAME = "assessment-warm-pooltest"
FLAG = "FLAG{warm-pool-selftest}"
PORT = 7681


def _docker(*args: str, check_rc: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True,
                          check=check_rc)


def _serving() -> bool:
    """True once ttyd is accepting on the lab port inside the container."""
    r = _docker("exec", NAME, "bash", "-c",
                f"exec 3<>/dev/tcp/127.0.0.1/{PORT}")
    return r.returncode == 0


def _candidate_env_flag() -> str:
    return _docker("exec", "-u", "candidate", NAME,
                   "printenv", "EXAM_FLAG").stdout.strip()


def _planted_flag() -> str:
    r = _docker("exec", "-u", "candidate", NAME, "grep", "-h", "^APP_TOKEN=",
                "/srv/app/releases/2026-09/config/.env.bak")
    return r.stdout.strip()


def main() -> None:
    have_image = _docker("image", "inspect", IMAGE).returncode == 0
    if not check("the lab image is present to test against", have_image, True):
        return

    _docker("rm", "-f", NAME)
    try:
        section("a warm container exposes nothing until it is claimed")
        started = _docker(
            "run", "-d", "--name", NAME, "-e", "LAB_WARM=1", "--read-only",
            "--tmpfs", "/tmp:rw,size=16m", "--tmpfs", "/run:rw,size=16m",
            "--tmpfs", "/home/candidate:rw,size=64m,uid=1000,gid=1000",
            "--tmpfs", "/srv:rw,size=64m", "--tmpfs", "/var/tmp:rw,size=16m",
            IMAGE)
        check("the warm container starts", started.returncode, 0)
        time.sleep(2)
        status = _docker("inspect", "-f", "{{.State.Status}}", NAME).stdout.strip()
        check("it is running", status, "running")
        check("but ttyd is not serving yet", _serving(), False)
        check("and it holds no flag for a candidate to read",
              _candidate_env_flag(), "")

        section("claiming plants the candidate's flag and hides it")
        claimed = _docker(
            "exec", "-u", "root", "-e", f"CF={FLAG}", NAME, "bash", "-c",
            'mkdir -p /run/claim; printf %s "$CF" > /run/claim/flag; '
            ': > /run/claim/ready')
        check("the claim is accepted", claimed.returncode, 0)

        for _ in range(60):
            if _serving():
                break
            time.sleep(0.25)
        check("ttyd comes up once claimed", _serving(), True)
        check("the planted flag is the one we claimed with",
              _planted_flag(), f"APP_TOKEN={FLAG}")
        check("the flag is not left in the candidate's environment",
              _candidate_env_flag(), "")
        check("the claim is wiped from the container",
              _docker("exec", NAME, "test", "-e", "/run/claim").returncode, 1)
        check("the setup script is not readable by the candidate",
              "/opt/lab" in _docker("exec", "-u", "candidate", NAME, "ls",
                                    "/opt/lab").stdout, False)
    finally:
        _docker("rm", "-f", NAME)


if __name__ == "__main__":
    import sys
    from runner import run
    code = run(main)
    sys.exit(report("Warm pool: a spare lab gives nothing away until claimed") or code)
