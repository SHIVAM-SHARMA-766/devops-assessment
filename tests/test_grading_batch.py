#!/usr/bin/env python3
"""One build per submission, every test case in the same container.

A container per test case meant Java ran `javac` again on each one — about four
seconds a case, none of it the candidate's code, and half an hour across a
drive of two hundred. It builds once now, which changes two things worth
pinning down: the cases share a container, so one must not be able to disturb
the next; and a build that fails has to fail the submission clearly rather than
leaving the compiler's message repeated against every case.
"""
import sys
import time

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx

ADDER = ("import java.util.Scanner;\n"
         "public class Main {\n"
         "  public static void main(String[] args) {\n"
         "    Scanner s = new Scanner(System.in);\n"
         "    System.out.println(s.nextInt() + s.nextInt());\n"
         "  }\n}\n")

WONT_BUILD = ("public class Main {\n"
              "  public static void main(String[] args) {\n"
              "    int x = \"not a number\";\n"
              "  }\n}\n")

# Writes a file next to its own class file, then reports whether the one from
# the previous case is still there. If the cases were leaking into each other
# the second would print "seen".
NOSY = ("import java.nio.file.*;\n"
        "public class Main {\n"
        "  public static void main(String[] args) throws Exception {\n"
        "    // Report on what the case before left behind, before leaving any.\n"
        "    System.out.println(Files.exists(Paths.get(\"/code/marker\")) ? \"seen\" : \"clean\");\n"
        "    System.out.println(Files.exists(Paths.get(\"scratch\")) ? \"stale\" : \"fresh\");\n"
        "    try { Files.write(Paths.get(\"/code/marker\"), \"x\".getBytes()); } catch (Exception e) {}\n"
        "    try { Files.write(Paths.get(\"scratch\"), \"x\".getBytes()); } catch (Exception e) {}\n"
        "  }\n}\n")

SLOW_FIRST = ("import java.util.Scanner;\n"
              "public class Main {\n"
              "  public static void main(String[] args) throws Exception {\n"
              "    Scanner s = new Scanner(System.in);\n"
              "    int n = s.nextInt();\n"
              "    if (n == 0) { while (true) { } }\n"
              "    System.out.println(n);\n"
              "  }\n}\n")


def wait_job(api, job_id, timeout=240):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = api.get(f"/execution/jobs/{job_id}").json()
        if body["status"] in ("done", "failed"):
            return body
        time.sleep(0.4)
    return {"status": "timeout", "result": {}}


def java_question(a, cases, *, seconds=15):
    r = a.post("/admin/questions", json={
        "code": fx.unique("batch"), "type": "programming",
        "title": "Add two numbers", "body_md": "Read two integers, print the sum.",
        "marks": 10, "allowed_languages": ["java"], "time_limit_seconds": seconds,
        "test_cases": cases,
    })
    assert r.status_code == 201, r.text
    return r.json()["id"]


def sitting(a, qid):
    exam = fx.make_exam(a, [qid])
    cand, uid, _ = fx.make_candidate(a, exam)
    fx.assign(a, exam, [uid])
    fx.publish(a, exam)
    return cand, fx.start(cand, exam)


def run_code(cand, attempt, qid, code):
    job = cand.post(f"/execution/attempts/{attempt}/run/{qid}",
                    json={"code": code, "language": "java"}).json()["job_id"]
    return wait_job(cand, job)


def main():
    """Java builds once per submission, not once per test case"""
    a = admin()
    visible = lambda n, stdin, out: {"name": n, "stdin": stdin, "expected_stdout": out,
                                     "is_hidden": False, "weight": 1}

    section("building once is the whole point")
    one = java_question(a, [visible("only", "2 3\n", "5")])
    six = java_question(a, [visible(f"case {i}", f"{i} 1\n", str(i + 1)) for i in range(6)])

    cand_one, attempt_one = sitting(a, one)
    cand_six, attempt_six = sitting(a, six)

    started = time.monotonic()
    first = run_code(cand_one, attempt_one, one, ADDER)
    alone = time.monotonic() - started

    started = time.monotonic()
    many = run_code(cand_six, attempt_six, six, ADDER)
    together = time.monotonic() - started

    check("one case passes", first["result"]["passed_count"], 1)
    check("six cases all pass", many["result"]["passed_count"], 6)
    # With a build per case this would be six times the single-case run. The
    # margin is wide on purpose: what is being asserted is that the build is not
    # repeated, not a particular speed on a particular machine.
    check(f"six cases cost far less than six builds ({alone:.1f}s → {together:.1f}s)",
          together < alone * 3, True)

    section("a submission that does not build")
    broken = run_code(cand_six, attempt_six, six, WONT_BUILD)
    result = broken["result"]
    check("nothing passes", result["passed_count"], 0)
    check("every case is still accounted for", result["total_count"], 6)
    check("the compiler's own words come back",
          "incompatible types" in (result["stderr"] or "").lower(), True)
    check("and it is said once, not repeated per case",
          (result["stderr"] or "").lower().count("incompatible types"), 1)

    section("one case cannot disturb the next")
    nosy_q = java_question(a, [visible("first", "1\n", "clean\nfresh"),
                               visible("second", "2\n", "clean\nfresh")])
    cand_nosy, attempt_nosy = sitting(a, nosy_q)
    nosy = run_code(cand_nosy, attempt_nosy, nosy_q, NOSY)
    tests = nosy["result"]["tests"]
    check("the build is read-only, so nothing is left behind in /code",
          [t["actual"].split()[0] for t in tests], ["clean", "clean"])
    check("and each case starts in an empty directory of its own",
          [t["actual"].split()[1] for t in tests], ["fresh", "fresh"])
    check("both cases pass", nosy["result"]["passed_count"], 2)

    section("a case that hangs takes only its own time")
    slow = java_question(a, [visible("hangs", "0\n", "never"),
                             visible("fine", "7\n", "7"),
                             visible("also fine", "9\n", "9")], seconds=3)
    cand_slow, attempt_slow = sitting(a, slow)
    started = time.monotonic()
    hung = run_code(cand_slow, attempt_slow, slow, SLOW_FIRST)
    elapsed = time.monotonic() - started
    tests = hung["result"]["tests"]
    check("the runaway case is killed", tests[0]["timed_out"], True)
    check("the cases after it still run", [t["passed"] for t in tests[1:]], [True, True])
    check("and scoring counts them", hung["result"]["passed_count"], 2)
    check(f"one hang does not eat the whole run ({elapsed:.1f}s)", elapsed < 60, True)

    section("each case gets its own input, and only its own")
    inputs = java_question(a, [visible("a", "11 0\n", "11"), visible("b", "0 22\n", "22"),
                               visible("c", "30 5\n", "35")])
    cand_in, attempt_in = sitting(a, inputs)
    got = run_code(cand_in, attempt_in, inputs, ADDER)
    check("every case is judged on its own stdin",
          [t["actual"].strip() for t in got["result"]["tests"]],
          ["11", "22", "35"])

    for c in (cand_one, cand_six, cand_nosy, cand_slow, cand_in):
        c.close()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
