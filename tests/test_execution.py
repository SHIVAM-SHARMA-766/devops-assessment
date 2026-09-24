#!/usr/bin/env python3
import sys, time
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx

GOOD = """import sys
data = sys.stdin.read().split()
n = int(data[0]); nums = [int(x) for x in data[1:1+n]]
uniq = sorted(set(nums), reverse=True)
print(uniq[1] if len(uniq) > 1 else uniq[0])
"""
WRONG = "print(0)\n"
CRASH = "raise SystemExit('boom')\n"
SLOW = "while True: pass\n"
HOSTILE = """import os, socket, subprocess
print("uid", os.getuid())
try:
    print("root listing", os.listdir("/root"))
except Exception as e:
    print("root listing blocked:", type(e).__name__)
try:
    print("shadow", open("/etc/shadow").read()[:40])
except Exception as e:
    print("shadow blocked:", type(e).__name__)
try:
    s = socket.create_connection(("1.1.1.1", 53), timeout=3); print("NETWORK REACHABLE")
except Exception as e:
    print("network blocked:", type(e).__name__)
try:
    open("/etc/passwd", "a").write("x"); print("ROOTFS WRITABLE")
except Exception as e:
    print("rootfs read-only:", type(e).__name__)
"""


def wait_job(api, job_id, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = api.get(f"/execution/jobs/{job_id}").json()
        if body["status"] in ("done", "failed"):
            return body
        time.sleep(1)
    return {"status": "timeout"}


def main():
    """Code execution and sandbox containment"""
    a = admin()
    ids = fx.make_questions(a)
    exam_id = fx.make_exam(a, [ids["programming"]])
    cand, user_id, _ = fx.make_candidate(a)
    fx.assign(a, exam_id, [user_id])
    fx.publish(a, exam_id)
    attempt_id = cand.post(f"/candidate/exams/{exam_id}/start").json()["attempt_id"]
    qid = ids["programming"]

    section("running candidate code")
    job = cand.post(f"/execution/attempts/{attempt_id}/run/{qid}",
                    json={"code": GOOD, "language": "python"}).json()["job_id"]
    body = wait_job(cand, job)
    check("run job completes", body["status"], "done")
    res = body.get("result", {})
    check("sample test passes for a correct solution", res.get("passed_count"), 1)
    check("only visible tests run on Run", res.get("total_count"), 1)
    check("visible test detail is returned", len(res.get("tests", [])), 1)

    job = cand.post(f"/execution/attempts/{attempt_id}/run/{qid}",
                    json={"code": WRONG, "language": "python"}).json()["job_id"]
    res = wait_job(cand, job).get("result", {})
    check("wrong solution fails the sample", res.get("passed_count"), 0)

    job = cand.post(f"/execution/attempts/{attempt_id}/run/{qid}",
                    json={"code": CRASH, "language": "python"}).json()["job_id"]
    res = wait_job(cand, job).get("result", {})
    check("a crashing program is reported, not swallowed", res.get("passed_count"), 0)
    check("stderr is captured", "boom" in str(res.get("tests")), True)

    section("resource limits")
    started = time.time()
    job = cand.post(f"/execution/attempts/{attempt_id}/run/{qid}",
                    json={"code": SLOW, "language": "python"}).json()["job_id"]
    res = wait_job(cand, job).get("result", {})
    check("an infinite loop is killed", res.get("timed_out"), True)
    check("timeout happens quickly", time.time() - started < 70, True)

    section("containment")
    job = cand.post(f"/execution/attempts/{attempt_id}/run/{qid}",
                    json={"code": HOSTILE, "language": "python"}).json()["job_id"]
    res = wait_job(cand, job).get("result", {})
    output = str(res.get("tests", ""))
    check("code does not run as root", "uid 0" in output, False)
    check("no network access from the runner", "NETWORK REACHABLE" in output, False)
    check("root filesystem is read-only", "ROOTFS WRITABLE" in output, False)
    check("cannot read /etc/shadow", "shadow blocked" in output, True)

    section("bash runtime")
    bash_q = a.post("/admin/questions", json={
        "code": fx.unique("bash"), "type": "programming", "module": "Scripting",
        "title": "Sum with bash", "language": "bash", "marks": 5,
        "test_cases": [{"name": "sample", "stdin": "2 3\n", "expected_stdout": "5",
                        "is_hidden": False, "weight": 1}],
    }).json()["id"]
    exam2 = fx.make_exam(a, [bash_q])
    cand2, uid2, _ = fx.make_candidate(a)
    fx.assign(a, exam2, [uid2]); fx.publish(a, exam2)
    att2 = cand2.post(f"/candidate/exams/{exam2}/start").json()["attempt_id"]
    job = cand2.post(f"/execution/attempts/{att2}/run/{bash_q}",
                     json={"code": "read a b\necho $((a + b))\n", "language": "bash"}).json()["job_id"]
    res = wait_job(cand2, job).get("result", {})
    check("bash solutions run and pass", res.get("passed_count"), 1)

    section("execution authorization")
    intruder, _, _ = fx.make_candidate(a)
    check("another candidate cannot run code on this attempt",
          intruder.post(f"/execution/attempts/{attempt_id}/run/{qid}",
                        json={"code": "print(1)", "language": "python"}).status_code, 404)
    check("another candidate cannot read the job",
          intruder.get(f"/execution/jobs/{job}").status_code, 404)

    section("grading a programming question end to end")
    cand.put(f"/candidate/attempts/{attempt_id}/answers/{qid}",
             json={"payload": {"code": GOOD, "language": "python"}})
    r = cand.post(f"/candidate/attempts/{attempt_id}/submit")
    check("submission succeeds", r.status_code, 200)
    check("the candidate is told nothing about marks", "score" in r.json(), False)

    # Grading happens asynchronously and is visible only to the admin.
    deadline = time.time() + 150
    detail = {}
    while time.time() < deadline:
        detail = a.get(f"/admin/attempts/{attempt_id}").json()["attempt"]
        if detail["final_score"] > 0:
            break
        time.sleep(3)
    check("hidden tests are graded after submit", detail.get("final_score"), 10.0)
    check("full marks for a fully correct solution", detail.get("percentage"), 100.0)

    for c in (a, cand, cand2, intruder):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
