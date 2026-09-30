#!/usr/bin/env python3
import json, sys, time
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx

# One problem. Four answers. The question never names a language.
SOLUTIONS = {
    "python": "a, b = input().split()\nprint(int(a) + int(b))\n",
    "bash": "read a b\necho $((a + b))\n",
    "javascript": ("const [a,b] = require('fs').readFileSync(0,'utf8').trim()"
                   ".split(/\\s+/).map(Number);\nconsole.log(a+b);\n"),
    "java": ("import java.util.*;\npublic class Main {\n"
             "  public static void main(String[] a){Scanner s=new Scanner(System.in);"
             "System.out.println(s.nextInt()+s.nextInt());}\n}\n"),
}


def make_question(a, **extra):
    body = {
        "code": fx.unique("anylang"), "type": "programming",
        "title": "Add two numbers",
        "body_md": "Read two integers and print their sum. Answer in any language.",
        "marks": 10, "time_limit_seconds": 15, "tags": ["scripting"],
        "test_cases": [
            {"name": "Example 1", "stdin": "2 3\n", "expected_stdout": "5",
             "is_hidden": False, "weight": 1},
            {"name": "hidden", "stdin": "40 2\n", "expected_stdout": "42",
             "is_hidden": True, "weight": 1},
        ],
    }
    body.setdefault("input_format", "One integer per line.")
    body.setdefault("output_format", "Their sum.")
    body.setdefault("constraints", "1 <= n <= 1000")
    body.update(extra)
    r = a.post("/admin/questions", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def wait_job(api, job_id, timeout=200):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = api.get(f"/execution/jobs/{job_id}").json()
        if body["status"] in ("done", "failed"):
            return body
        time.sleep(1.5)
    return {"status": "timeout"}


def main():
    """One programming question, answered in whichever language the candidate likes"""
    a = admin()

    section("a question does not have to name a language")
    qid = make_question(a)
    stored = a.get(f"/admin/questions/{qid}").json()
    check("no language is forced", stored["allowed_languages"], [])
    check("the catalogue lists every runtime",
          {l["key"] for l in a.get("/admin/languages").json()},
          {"python", "javascript", "java", "bash"})

    exam = fx.make_exam(a, [qid])
    fx.publish(a, exam)
    cand, uid, _ = fx.make_candidate(a, exam)
    attempt = fx.start(cand, exam)

    section("the candidate is offered all of them")
    paper = cand.get(f"/candidate/attempts/{attempt}").json()["questions"][0]
    offered = {l["key"] for l in paper["languages"]}
    check("every language is offered", offered, {"python", "javascript", "java", "bash"})
    check("each comes with a starter",
          all(l["starter"].strip() for l in paper["languages"]), True)
    check("the Java starter declares class Main",
          "class Main" in next(l for l in paper["languages"] if l["key"] == "java")["starter"], True)

    section("the candidate gets the whole statement, not just the task")
    check("what arrives on stdin", paper["input_format"], "One integer per line.")
    check("what to print", paper["output_format"], "Their sum.")
    check("and how big the input gets", paper["constraints"], "1 <= n <= 1000")
    check("samples are shown", len(paper["sample_tests"]), 1)
    check("hidden ones are counted, not shown", paper["hidden_test_count"], 1)
    blob = json.dumps(paper)
    check("no hidden test leaks its input", "hidden-stdin" in blob, False)
    check("and no reference solution is sent", "reference_solution" in blob, False)

    section("the same question passes in every language")
    for language, code in SOLUTIONS.items():
        job = cand.post(f"/execution/attempts/{attempt}/run/{qid}",
                        json={"code": code, "language": language}).json()["job_id"]
        res = wait_job(cand, job).get("result", {})
        check(f"{language} passes the example", res.get("passed_count"), 1)

    section("grading follows the language the candidate chose")
    cand.put(f"/candidate/attempts/{attempt}/answers/{qid}",
             json={"payload": {"code": SOLUTIONS["java"], "language": "java"}})
    cand.post(f"/candidate/attempts/{attempt}/submit")
    deadline = time.time() + 200
    score = 0
    while time.time() < deadline:
        score = a.get(f"/admin/attempts/{attempt}").json()["attempt"]["final_score"]
        if score:
            break
        time.sleep(3)
    check("a Java answer scores on a language-neutral question", score, 10.0)
    cand.close()

    section("an author can still restrict the languages")
    limited = make_question(a, allowed_languages=["python", "java"],
                            starters={"python": "# your code here\n"})
    exam2 = fx.make_exam(a, [limited])
    fx.publish(a, exam2)
    c2, _, _ = fx.make_candidate(a, exam2)
    att2 = fx.start(c2, exam2)
    paper2 = c2.get(f"/candidate/attempts/{att2}").json()["questions"][0]
    check("only the allowed languages are offered",
          {l["key"] for l in paper2["languages"]}, {"python", "java"})
    check("the author's own starter is used",
          next(l for l in paper2["languages"] if l["key"] == "python")["starter"],
          "# your code here\n")
    check("a language without a custom starter falls back to the runtime's",
          "class Main" in next(l for l in paper2["languages"] if l["key"] == "java")["starter"], True)

    section("the restriction is enforced on the server, not the dropdown")
    blocked = c2.post(f"/execution/attempts/{att2}/run/{limited}",
                      json={"code": SOLUTIONS["bash"], "language": "bash"})
    check("a disallowed language is refused", blocked.status_code, 422)
    check("and says what is allowed", "python" in blocked.json()["detail"], True)
    nonsense = c2.post(f"/execution/attempts/{att2}/run/{limited}",
                       json={"code": "x", "language": "malbolge"})
    check("an unknown language is refused", nonsense.status_code, 422)

    section("authoring validation")
    bad = a.post("/admin/questions", json={
        "code": fx.unique("badlang"), "type": "programming", "title": "Bad language",
        "marks": 5, "allowed_languages": ["cobol"],
        "test_cases": [{"name": "t", "stdin": "", "expected_stdout": "x",
                        "is_hidden": False, "weight": 1}]})
    check("an unknown language is refused at authoring time", bad.status_code, 422)
    still_needs_tests = a.post("/admin/questions", json={
        "code": fx.unique("notests"), "type": "programming", "title": "No tests", "marks": 5})
    check("test cases are still required", still_needs_tests.status_code, 422)

    c2.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
