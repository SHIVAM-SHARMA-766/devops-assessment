#!/usr/bin/env python3
"""
Seed a realistic DevOps fresher exam so the platform is demonstrable in one
command: a question bank across the syllabus, one exam, and two candidates.

    python3 scripts/seed_demo.py [--base http://127.0.0.1:3000]
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests"))
from client import Api  # noqa: E402

QUESTIONS = [
    dict(code="lin-01", type="mcq", module="Linux", difficulty="easy",
         title="Current working directory", marks=2, negative_marks=0.5,
         body_md=("You have just opened a shell on an unfamiliar server and you are "
                  "not sure where you are in the filesystem.\n\n"
                  "**Which command prints the directory you are currently in?**\n\n"
                  "```\n$ ???\n/home/deploy/releases/2026-09\n```"),
         hint="It is three letters and stands for *print working directory*.",
         tags=["linux", "commands"],
         options=[{"text": "ls"}, {"text": "pwd", "is_correct": True},
                  {"text": "cd"}, {"text": "whoami"}]),
    dict(code="lin-02", type="msq", module="Linux", difficulty="medium",
         title="Permission classes", marks=3, msq_scoring="partial",
         body_md=("Linux file permissions are expressed for three separate classes "
                  "of user.\n\n"
                  "```\n-rw-r----- 1 deploy ops 4096 Sep 24 10:12 app.env\n```\n\n"
                  "**Select every class that Linux applies permissions to.**\n\n"
                  "Partial credit applies: each correct choice earns marks, each "
                  "wrong choice cancels one out."),
         tags=["linux", "permissions"],
         options=[{"text": "Owner", "is_correct": True}, {"text": "Group", "is_correct": True},
                  {"text": "Others", "is_correct": True}, {"text": "Root"}]),
    dict(code="net-01", type="mcq", module="Networking", difficulty="easy",
         title="HTTPS port", marks=2,
         body_md=("A service is refusing connections and you are checking whether it "
                  "is listening on the expected port.\n\n"
                  "```\n$ ss -tlnp | grep nginx\nLISTEN 0 511 0.0.0.0:????\n```\n\n"
                  "**Which port does HTTPS use by default?**"),
         tags=["networking", "ports"],
         options=[{"text": "80"}, {"text": "22"}, {"text": "443", "is_correct": True},
                  {"text": "8080"}]),
    dict(code="net-02", type="mcq", module="Networking", difficulty="medium",
         title="Transport protocols", marks=2,
         body_md=("You are choosing a transport protocol for a service that must not "
                  "lose or reorder messages.\n\n"
                  "**Which protocol guarantees ordered, reliable delivery?**"),
         tags=["networking", "tcp"],
         options=[{"text": "UDP"}, {"text": "TCP", "is_correct": True},
                  {"text": "ICMP"}, {"text": "ARP"}]),
    dict(code="git-01", type="short", module="Git", difficulty="easy",
         title="Create and switch branch", marks=2,
         body_md=("You are on `main` and want to start work on a fix, on a new branch "
                  "called `hotfix/login`, without running two separate commands.\n\n"
                  "**Type the git command that creates the branch and switches to it.**\n\n"
                  "Write only the command and its flag, not the branch name."),
         hint="There are two accepted answers: one uses `checkout`, the newer one uses `switch`.",
         accepted_answers=["git checkout -b", "git switch -c"], tags=["git"]),
    dict(code="dok-01", type="mcq", module="Docker", difficulty="easy",
         title="Image versus container", marks=2,
         body_md=("```\n$ docker run -d --name web nginx:1.27\n```\n\n"
                  "**In the command above, what is the relationship between "
                  "`nginx:1.27` and `web`?**"),
         tags=["docker"],
         options=[{"text": "A container is a running instance of an image", "is_correct": True},
                  {"text": "An image is a running instance of a container"},
                  {"text": "They are the same thing"},
                  {"text": "An image can only run one container ever"}]),
    dict(code="cld-01", type="mcq", module="Cloud", difficulty="easy",
         title="Service models", marks=2,
         body_md=("Your team provisions virtual machines and is responsible for the "
                  "operating system, patching and everything above it. The provider is "
                  "responsible for the hardware and the hypervisor.\n\n"
                  "**EC2 is an example of which cloud service model?**"),
         tags=["cloud", "aws"],
         options=[{"text": "SaaS"}, {"text": "PaaS"},
                  {"text": "IaaS", "is_correct": True}, {"text": "FaaS"}]),
    dict(code="sec-01", type="msq", module="Security", difficulty="medium",
         title="Handling secrets", marks=3, msq_scoring="partial",
         body_md=("A reviewer has asked how the service will receive its database "
                  "password in production.\n\n"
                  "**Select every approach that is acceptable.**\n\n"
                  "Partial credit applies, so a wrong selection cancels a right one."),
         tags=["security", "secrets"],
         options=[{"text": "A managed secrets manager", "is_correct": True},
                  {"text": "Environment variables injected at deploy time", "is_correct": True},
                  {"text": "Committed to the repository"},
                  {"text": "Hardcoded in the Dockerfile"}]),
    dict(code="cicd-01", type="mcq", module="CI/CD", difficulty="easy",
         title="Pipeline order", marks=2,
         body_md=("A pipeline runs on every push to `main`:\n\n"
                  "```yaml\njobs:\n  ???:\n    runs-on: ubuntu-latest\n"
                  "    steps:\n      - run: make\n```\n\n"
                  "**Which stage runs first in a typical CI pipeline?**"),
         tags=["cicd"],
         options=[{"text": "Deploy"}, {"text": "Build", "is_correct": True},
                  {"text": "Release"}, {"text": "Rollback"}]),
    dict(code="scr-01", type="programming", module="Scripting", difficulty="medium",
         title="Second largest number", marks=10, language="python",
         body_md=("Read an integer **N** on the first line, then **N** integers on "
                  "the next line.\n\n"
                  "Print the **second largest distinct value**.\n\n"
                  "### Rules\n\n"
                  "- Duplicates count once: in `7 7 2 9` the distinct values are "
                  "`2, 7, 9`, so the answer is `7`\n"
                  "- If every value is the same, print that value\n"
                  "- Values may be negative\n\n"
                  "Use the examples on the right to check your solution before you "
                  "submit. Hidden tests also run when you submit the exam."),
         hint="Put the values in a set first, then sort descending and take index 1.",
         starter_code="import sys\n\ndata = sys.stdin.read().split()\n",
         tags=["python", "algorithms"],
         test_cases=[
             # Two visible examples: enough for a candidate to check their own
             # work before submitting, without giving away the edge cases.
             dict(name="Example 1", stdin="5\n3 1 4 1 5\n", expected_stdout="4",
                  is_hidden=False, weight=1),
             dict(name="Example 2", stdin="4\n7 7 2 9\n", expected_stdout="7",
                  is_hidden=False, weight=1),
             dict(name="negatives", stdin="4\n-5 -1 -3 -2\n", expected_stdout="-2",
                  is_hidden=True, weight=1),
             dict(name="all equal", stdin="3\n5 5 5\n", expected_stdout="5",
                  is_hidden=True, weight=1),
             dict(name="two values", stdin="2\n8 3\n", expected_stdout="3",
                  is_hidden=True, weight=1),
         ]),
    dict(code="scr-03", type="programming", module="Scripting", difficulty="easy",
         title="Reverse the words", marks=8, language="javascript",
         body_md=("Read one line and print its words in **reverse order**, separated "
                  "by single spaces.\n\n"
                  "### Rules\n\n"
                  "- Collapse runs of whitespace to one space\n"
                  "- Print nothing extra\n\n"
                  "Use the examples on the right to check your solution before you submit."),
         hint="`readFileSync(0, 'utf8')` reads all of stdin in Node.",
         starter_code="const input = require('fs').readFileSync(0, 'utf8').trim();\n",
         tags=["javascript"],
         test_cases=[
             dict(name="Example 1", stdin="deploy the app now\n",
                  expected_stdout="now app the deploy", is_hidden=False, weight=1),
             dict(name="Example 2", stdin="one\n", expected_stdout="one",
                  is_hidden=False, weight=1),
             dict(name="extra spaces", stdin="a   b  c\n", expected_stdout="c b a",
                  is_hidden=True, weight=1),
         ]),
    dict(code="scr-04", type="programming", module="Scripting", difficulty="medium",
         title="Count distinct values", marks=8, language="java",
         body_md=("Read an integer **N**, then **N** integers.\n\n"
                  "Print how many **distinct** values there were.\n\n"
                  "Use the examples on the right to check your solution before you submit."),
         hint="A HashSet ignores duplicates for you; print its size.",
         starter_code=("import java.util.*;\n\npublic class Main {\n"
                       "    public static void main(String[] args) {\n"
                       "        Scanner sc = new Scanner(System.in);\n\n    }\n}\n"),
         tags=["java"],
         test_cases=[
             dict(name="Example 1", stdin="5\n1 2 2 3 3\n", expected_stdout="3",
                  is_hidden=False, weight=1),
             dict(name="Example 2", stdin="4\n7 7 7 7\n", expected_stdout="1",
                  is_hidden=False, weight=1),
             dict(name="all distinct", stdin="3\n5 9 -2\n", expected_stdout="3",
                  is_hidden=True, weight=1),
         ]),
    dict(code="scr-02", type="programming", module="Scripting", difficulty="easy",
         title="Count matching lines", marks=6, language="bash",
         body_md=("Read lines from standard input and print **how many of them "
                  "contain the word `ERROR`**.\n\n"
                  "### Rules\n\n"
                  "- Match is case sensitive: `error` does not count\n"
                  "- Print only the number, nothing else\n"
                  "- Empty input should print `0`\n\n"
                  "Use the examples on the right to check your solution before you "
                  "submit. Hidden tests also run when you submit the exam."),
         hint="`grep -c` counts matching lines and is happy reading from stdin.",
         starter_code="#!/bin/bash\n",
         tags=["bash"],
         test_cases=[
             dict(name="Example 1", stdin="ok\nERROR disk\nfine\nERROR net\n",
                  expected_stdout="2", is_hidden=False, weight=1),
             dict(name="Example 2", stdin="ERROR one\nERROR two\nERROR three\n",
                  expected_stdout="3", is_hidden=False, weight=1),
             dict(name="none match", stdin="all\nis\nwell\n", expected_stdout="0",
                  is_hidden=True, weight=1),
             dict(name="empty input", stdin="", expected_stdout="0",
                  is_hidden=True, weight=1),
         ]),
]

PRACTICAL = dict(
    code="prac-01", type="practical", module="Linux", difficulty="medium",
    title="Find the production secret", marks=10, per_candidate_flag=True,
    body_md=("You have a shell on a Linux machine. It has **no internet access**.\n\n"
             "Somewhere on the filesystem a file contains the string "
             "`production-secret`. That same file holds your flag on the "
             "`APP_TOKEN` line.\n\n"
             "### What to do\n\n"
             "1. Find the file that contains `production-secret`\n"
             "2. Read the `APP_TOKEN` value out of it\n"
             "3. Paste that value into the answer box\n\n"
             "```\nAPP_TOKEN=FLAG{...}\n```\n\n"
             "There are decoy files containing the wrong flag, so check you have "
             "the right one. **Your flag is unique to you** — a flag copied from "
             "another candidate will not score."),
    hint="`grep -r` searches file contents recursively. Send stderr to /dev/null to quieten it.",
    tags=["linux", "find", "grep"],
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("WEB_BASE", "http://127.0.0.1:3000"))
    parser.add_argument("--admin-email", default=os.environ.get("ADMIN_EMAIL", "admin@example.com"))
    parser.add_argument("--admin-password", default=os.environ.get("ADMIN_PASSWORD", "AdminPass12345"))
    args = parser.parse_args()

    os.environ["API_BASE"] = args.base
    import importlib, client
    importlib.reload(client)

    api = client.Api()
    if api.login(args.admin_email, args.admin_password).status_code != 200:
        print("Admin login failed. Check ADMIN_EMAIL / ADMIN_PASSWORD.", file=sys.stderr)
        return 1

    env = api.post("/admin/environments", json={
        "name": "linux-basic", "image": "assessment/lab-linux:1",
        "network_enabled": False, "cpu_limit": 0.5, "memory_mb": 256,
    })
    env_id = env.json()["id"] if env.status_code == 201 else next(
        e["id"] for e in api.get("/admin/environments").json() if e["name"] == "linux-basic")

    ids = []
    for spec in QUESTIONS + [dict(PRACTICAL, environment_id=env_id)]:
        r = api.post("/admin/questions", json=spec)
        if r.status_code == 201:
            ids.append(r.json()["id"])
            print(f"  question {spec['code']:<10} created")
        elif r.status_code == 409:
            existing = api.get(f"/admin/questions?search={spec['title']}").json()
            match = next((q for q in existing if q["code"] == spec["code"]), None)
            if match:
                ids.append(match["id"])
                print(f"  question {spec['code']:<10} already present")
        else:
            print(f"  question {spec['code']:<10} FAILED: {r.text[:160]}", file=sys.stderr)

    exam = api.post("/admin/exams", json={
        "title": "DevOps Fresher Assessment", "duration_minutes": 90,
        "description": "Linux, networking, Git, scripting, Docker, cloud and security.",
        "max_attempts": 1, "passing_percent": 50.0, "require_fullscreen": True,
        "show_results_to_candidate": False,
    })
    exam_id = exam.json()["id"]

    # Theory and practical live in their own sections. The paper builder also
    # enforces the ordering, so this is for the admin's benefit, not the
    # candidate's safety.
    theory = api.post(f"/admin/exams/{exam_id}/sections",
                      json={"name": "Theory", "position": 1}).json()["id"]
    practical = api.post(f"/admin/exams/{exam_id}/sections",
                         json={"name": "Practical", "position": 2}).json()["id"]

    theory_types = {"mcq", "msq", "short"}
    for position, (qid, spec) in enumerate(
            zip(ids, QUESTIONS + [PRACTICAL]), start=1):
        section = theory if spec["type"] in theory_types else practical
        api.post(f"/admin/exams/{exam_id}/questions",
                 json={"question_id": qid, "section_id": section, "position": position})

    candidates = []
    for name, email in [("Asha Verma", "asha@example.com"), ("Rahul Nair", "rahul@example.com")]:
        r = api.post("/admin/candidates", params={
            "email": email, "full_name": name, "password": "CandPass12345"})
        if r.status_code == 201:
            candidates.append(r.json()["id"])
            print(f"  candidate {email} created (password CandPass12345)")
        else:
            match = next((c for c in api.get(f"/admin/candidates?search={email}").json()
                          if c["email"] == email), None)
            if match:
                candidates.append(match["id"])
                print(f"  candidate {email} already present")

    api.post(f"/admin/exams/{exam_id}/candidates", json=candidates)
    api.post(f"/admin/exams/{exam_id}/status?status_value=live")
    api.post(f"/admin/exams/{exam_id}/registration?open=true&code=DEVOPS-2026")

    print(f"\nSeeded exam #{exam_id} with {len(ids)} questions, published and assigned.")
    print(f"  Admin      {args.admin_email}")
    print(f"  Candidates asha@example.com / rahul@example.com  (CandPass12345)")
    print(f"  Reg code   DEVOPS-2026  (registration is open)")
    print(f"  Open       {args.base}")
    api.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
