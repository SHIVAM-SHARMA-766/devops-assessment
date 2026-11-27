#!/usr/bin/env python3
import hashlib, hmac, os, subprocess, sys, time
sys.path.insert(0, __file__.rsplit("/", 1)[0])
import terminal
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def flag_secret() -> str:
    for line in open(os.path.join(os.path.dirname(__file__), "..", ".env")):
        if line.startswith("FLAG_SECRET="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("FLAG_SECRET not found in .env")


def derive(attempt_id: int, question_id: int) -> str:
    digest = hmac.new(flag_secret().encode(),
                      f"{attempt_id}:{question_id}".encode(), hashlib.sha256).hexdigest()[:16]
    return f"FLAG{{{digest}}}"


def wait_sandbox(api, attempt_id, qid, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = api.get(f"/execution/attempts/{attempt_id}/sandbox/{qid}").json()
        if body.get("state") in ("ready", "failed"):
            return body
        time.sleep(2)
    return {"state": "timeout"}


def sh(container, command):
    """Host-side probe, for facts about the container itself.

    Never used to check what a candidate's shell can see: docker exec re-injects
    the container's configured environment, so it would report a flag the real
    shell does not have. Those checks go through terminal.run().
    """
    return subprocess.run(["docker", "exec", "-u", "candidate", container, "bash", "-lc", command],
                          capture_output=True, text=True).stdout.strip()


def main():
    """Practical terminal sandbox: isolation, per-candidate flags, grading"""
    a = admin()
    qid, env_id = fx.make_practical(a)
    exam_id = fx.make_exam(a, [qid])

    cand, uid, _ = fx.make_candidate(a, exam_id)
    other, uid2, _ = fx.make_candidate(a, exam_id)
    fx.publish(a, exam_id)

    att1 = fx.start(cand, exam_id)
    att2 = fx.start(other, exam_id)

    section("provisioning")
    r = cand.post(f"/execution/attempts/{att1}/sandbox/{qid}")
    check("candidate can request an environment", r.status_code, 200)
    state = wait_sandbox(cand, att1, qid)
    check("environment becomes ready", state.get("state"), "ready")
    if state.get("state") != "ready":
        print("   sandbox error:", state.get("error"))
        return

    # "Ready" has to mean usable. docker run returns before the entrypoint has
    # planted the flag and run the question's setup, and reporting ready at
    # that moment handed candidates a machine whose task did not exist yet.
    #
    # Warm-pool spares wear the same assessment=sandbox label, so skip those:
    # an unclaimed one has run no setup and serves no shell by design, and it is
    # not the machine this candidate was handed.
    names = subprocess.run(
        ["docker", "ps", "--filter", "label=assessment=sandbox",
         "--format", "{{.Names}}"], capture_output=True, text=True
    ).stdout.split()
    name = next(n for n in names if not n.startswith("assessment-warm-"))
    check("ready means the setup has already run",
          sh(name, "test -f /srv/app/releases/2026-09/config/.env.bak && echo yes"), "yes")
    check("and the shell is already serving",
          sh(name, "bash -c 'exec 3<>/dev/tcp/127.0.0.1/7681' && echo up"), "up")

    other.post(f"/execution/attempts/{att2}/sandbox/{qid}")
    state2 = wait_sandbox(other, att2, qid)
    check("a second candidate gets their own environment", state2.get("state"), "ready")

    c1, c2 = f"sbx-{att1}-{qid}", f"sbx-{att2}-{qid}"

    section("solving it through the real browser terminal")
    cookie1 = cand.http.cookies.get("assessment_session")
    cookie2 = other.http.cookies.get("assessment_session")
    sid1, sid2 = state["session_id"], state2["session_id"]

    # Searched without being told where, but only where a file can actually be.
    #
    # This used to grep from `/`, which walks /proc and /sys — minutes of kernel
    # nodes before it reaches /srv, and how many minutes depends on how busy the
    # host is. The check then passed alone and failed inside the full suite,
    # which is a test measuring the machine rather than the software. What it is
    # here to prove is that the proxy carries a real shell and the planted file
    # is reachable from it, and these directories prove both in under a second.
    out = terminal.run(sid1, cookie1,
                       ["grep -rl production-secret /srv /home /etc /opt /var "
                        "2>/dev/null"],
                       expect="/srv/app/releases", timeout=60.0)
    check("the terminal proxy carries a real shell", "$" in out or "#" in out, True)
    check("the target file is discoverable with grep", "/srv/app/releases" in out, True)
    check("the lab build script is not readable by the candidate", "/opt/lab" in out, False)

    expected1 = derive(att1, qid)
    out = terminal.run(sid1, cookie1,
                       ["grep -rh ^APP_TOKEN= /srv/app/releases/2026-09/config/.env.bak"],
                       expect=expected1)
    check("the flag is readable once found", expected1 in out, True)

    section("per-candidate flags")
    expected2 = derive(att2, qid)
    out2 = terminal.run(sid2, cookie2,
                        ["grep -rh ^APP_TOKEN= /srv/app/releases/2026-09/config/.env.bak"],
                        expect=expected2)
    check("the second candidate has a different flag", expected2 != expected1, True)
    check("each candidate sees only their own flag", expected2 in out2 and expected1 not in out2, True)
    solved, solved2 = expected1, expected2

    section("containment")
    check("the shell is unprivileged", sh(c1, "id -u"), "1000")
    # No `expect` here: the shell echoes the command back, so any marker that
    # appears in the command text would match before the output exists. The
    # completion sentinel is the correct signal.
    leak = terminal.run(sid1, cookie1, ["echo MARK-$(env | grep -c EXAM_FLAG)-END"])
    check("the flag is not in the candidate shell environment", "MARK-0-END" in leak, True)
    whoami = terminal.run(sid1, cookie1, ["id -u"], expect="1000")
    check("the terminal session itself is unprivileged", "1000" in whoami, True)
    net = subprocess.run(["docker", "exec", c1, "timeout", "4", "bash", "-c",
                          "cat < /dev/null > /dev/tcp/1.1.1.1/53"], capture_output=True)
    check("no internet access from the lab", net.returncode != 0, True)
    db_reach = subprocess.run(["docker", "exec", c1, "timeout", "4", "bash", "-c",
                               "cat < /dev/null > /dev/tcp/db/5432"], capture_output=True)
    check("the lab cannot reach the database", db_reach.returncode != 0, True)
    api_reach = subprocess.run(["docker", "exec", c1, "timeout", "4", "bash", "-c",
                                "cat < /dev/null > /dev/tcp/api/8000"], capture_output=True)
    check("the lab cannot reach the API", api_reach.returncode != 0, True)
    ro = subprocess.run(["docker", "exec", "-u", "candidate", c1, "bash", "-c",
                         "touch /etc/probe"], capture_output=True)
    check("the root filesystem is read-only", ro.returncode != 0, True)
    check("no host port is published for the lab",
          subprocess.run(["docker", "port", c1], capture_output=True, text=True).stdout.strip(), "")

    section("terminal proxy authorization")
    check("an anonymous websocket is refused", terminal.expect_rejected(sid1, None), True)
    check("another candidate cannot attach to this terminal",
          terminal.expect_rejected(sid1, cookie2), True)

    section("answer grading")
    cand.put(f"/candidate/attempts/{att1}/answers/{qid}",
             json={"payload": {"text": solved2}})
    cand.post(f"/candidate/attempts/{att1}/submit")
    check("another candidate's flag scores nothing",
          a.get(f"/admin/attempts/{att1}").json()["attempt"]["final_score"], 0.0)

    other.put(f"/candidate/attempts/{att2}/answers/{qid}", json={"payload": {"text": solved2}})
    other.post(f"/candidate/attempts/{att2}/submit")
    check("your own flag scores full marks",
          a.get(f"/admin/attempts/{att2}").json()["attempt"]["final_score"], 10.0)

    section("cleanup")
    time.sleep(14)  # let the worker sweep
    names = subprocess.run(["docker", "ps", "-a", "--filter", "label=assessment=sandbox",
                            "--format", "{{.Names}}"], capture_output=True, text=True).stdout
    check("sandboxes for finished attempts are reaped", c1 not in names, True)

    for c in (a, cand, other):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
