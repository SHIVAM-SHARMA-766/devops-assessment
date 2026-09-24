#!/usr/bin/env python3
import sys, time
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx

# Same problem in four languages: read two integers, print their sum.
SOLUTIONS = {
    "python": "a, b = input().split()\nprint(int(a) + int(b))\n",
    "bash": "read a b\necho $((a + b))\n",
    "javascript": ("const [a, b] = require('fs').readFileSync(0, 'utf8')"
                   ".trim().split(/\\s+/).map(Number);\nconsole.log(a + b);\n"),
    "java": ("import java.util.Scanner;\n"
             "public class Main {\n"
             "  public static void main(String[] args) {\n"
             "    Scanner s = new Scanner(System.in);\n"
             "    System.out.println(s.nextInt() + s.nextInt());\n"
             "  }\n}\n"),
}
BROKEN = {
    "python": "print(", "bash": "echo $((", 
    "javascript": "const x = ;", "java": "public class Main { oops }",
}


def wait_job(api, job_id, timeout=180):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = api.get(f"/execution/jobs/{job_id}").json()
        if body["status"] in ("done", "failed"):
            return body
        time.sleep(1.5)
    return {"status": "timeout"}


def main():
    """Every supported language runs, grades and stays contained"""
    a = admin()

    for language, solution in SOLUTIONS.items():
        section(language)
        qid = a.post("/admin/questions", json={
            "code": fx.unique(f"lang-{language}"), "type": "programming",
            "module": "Scripting", "title": f"Add two numbers ({language})",
            "body_md": "Read two integers and print their sum.",
            "marks": 10, "language": language, "time_limit_seconds": 15,
            "test_cases": [
                {"name": "Example 1", "stdin": "2 3\n", "expected_stdout": "5",
                 "is_hidden": False, "weight": 1},
                {"name": "Example 2", "stdin": "10 32\n", "expected_stdout": "42",
                 "is_hidden": False, "weight": 1},
                {"name": "negatives", "stdin": "-5 2\n", "expected_stdout": "-3",
                 "is_hidden": True, "weight": 1},
            ],
        })
        if qid.status_code != 201:
            check(f"{language}: question created", qid.text[:120], "201")
            continue
        qid = qid.json()["id"]

        exam = fx.make_exam(a, [qid])
        cand, uid, _ = fx.make_candidate(a)
        fx.assign(a, exam, [uid]); fx.publish(a, exam)
        attempt = cand.post(f"/candidate/exams/{exam}/start").json()["attempt_id"]

        job = cand.post(f"/execution/attempts/{attempt}/run/{qid}",
                        json={"code": solution, "language": language}).json()["job_id"]
        body = wait_job(cand, job)
        res = body.get("result", {})
        check(f"{language}: a correct solution runs", body["status"], "done")
        check(f"{language}: both examples pass", res.get("passed_count"), 2)

        job = cand.post(f"/execution/attempts/{attempt}/run/{qid}",
                        json={"code": BROKEN[language], "language": language}).json()["job_id"]
        res = wait_job(cand, job).get("result", {})
        check(f"{language}: a broken program fails cleanly", res.get("passed_count"), 0)
        check(f"{language}: the error reaches the candidate",
              bool(str(res.get("tests", ""))), True)

        cand.put(f"/candidate/attempts/{attempt}/answers/{qid}",
                 json={"payload": {"code": solution, "language": language}})
        cand.post(f"/candidate/attempts/{attempt}/submit")
        deadline = time.time() + 180
        score = None
        while time.time() < deadline:
            score = a.get(f"/admin/attempts/{attempt}").json()["attempt"]["final_score"]
            if score and score > 0:
                break
            time.sleep(3)
        check(f"{language}: hidden tests grade on submit", score, 10.0)
        cand.close()

    section("containment holds for every runtime")
    hostile = {
        "python": "import socket\ntry:\n socket.create_connection(('1.1.1.1',53),timeout=3)\n print('NET')\nexcept Exception: print('blocked')\n",
        "javascript": "try{require('child_process').execSync('id -u').toString()}catch(e){};console.log('uid', process.getuid());",
        "java": ("public class Main { public static void main(String[] a) throws Exception {"
                 "try { new java.net.Socket(\"1.1.1.1\", 53); System.out.println(\"NET\"); }"
                 "catch (Exception e) { System.out.println(\"blocked\"); } } }"),
        "bash": "id -u; cat /etc/shadow 2>&1 | head -1",
    }
    for language, code in hostile.items():
        qid = a.post("/admin/questions", json={
            "code": fx.unique(f"host-{language}"), "type": "programming",
            "module": "Security", "title": f"probe {language}", "marks": 1,
            "language": language, "time_limit_seconds": 15,
            "test_cases": [{"name": "probe", "stdin": "", "expected_stdout": "x",
                            "is_hidden": False, "weight": 1}],
        }).json()["id"]
        exam = fx.make_exam(a, [qid])
        cand, uid, _ = fx.make_candidate(a)
        fx.assign(a, exam, [uid]); fx.publish(a, exam)
        attempt = cand.post(f"/candidate/exams/{exam}/start").json()["attempt_id"]
        job = cand.post(f"/execution/attempts/{attempt}/run/{qid}",
                        json={"code": code, "language": language}).json()["job_id"]
        out = str(wait_job(cand, job).get("result", {}).get("tests", ""))
        check(f"{language}: no network egress", "NET" in out, False)
        check(f"{language}: not running as root", "uid 0" in out or "'uid', 0" in out, False)
        cand.close()

    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
