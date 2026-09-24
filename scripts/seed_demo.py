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
         body_md="Which command displays the current working directory?",
         tags=["linux", "commands"],
         options=[{"text": "ls"}, {"text": "pwd", "is_correct": True},
                  {"text": "cd"}, {"text": "whoami"}]),
    dict(code="lin-02", type="msq", module="Linux", difficulty="medium",
         title="Permission classes", marks=3, msq_scoring="partial",
         body_md="Which of these are valid Linux file permission classes?",
         tags=["linux", "permissions"],
         options=[{"text": "Owner", "is_correct": True}, {"text": "Group", "is_correct": True},
                  {"text": "Others", "is_correct": True}, {"text": "Root"}]),
    dict(code="net-01", type="mcq", module="Networking", difficulty="easy",
         title="HTTPS port", marks=2,
         body_md="Which port does HTTPS use by default?",
         tags=["networking", "ports"],
         options=[{"text": "80"}, {"text": "22"}, {"text": "443", "is_correct": True},
                  {"text": "8080"}]),
    dict(code="net-02", type="mcq", module="Networking", difficulty="medium",
         title="Transport protocols", marks=2,
         body_md="Which protocol guarantees ordered, reliable delivery?",
         tags=["networking", "tcp"],
         options=[{"text": "UDP"}, {"text": "TCP", "is_correct": True},
                  {"text": "ICMP"}, {"text": "ARP"}]),
    dict(code="git-01", type="short", module="Git", difficulty="easy",
         title="Create and switch branch", marks=2,
         body_md="Which single git command creates a new branch and switches to it?",
         accepted_answers=["git checkout -b", "git switch -c"], tags=["git"]),
    dict(code="dok-01", type="mcq", module="Docker", difficulty="easy",
         title="Image versus container", marks=2,
         body_md="What is the relationship between a Docker image and a container?",
         tags=["docker"],
         options=[{"text": "A container is a running instance of an image", "is_correct": True},
                  {"text": "An image is a running instance of a container"},
                  {"text": "They are the same thing"},
                  {"text": "An image can only run one container ever"}]),
    dict(code="cld-01", type="mcq", module="Cloud", difficulty="easy",
         title="Service models", marks=2,
         body_md="EC2 is an example of which cloud service model?",
         tags=["cloud", "aws"],
         options=[{"text": "SaaS"}, {"text": "PaaS"},
                  {"text": "IaaS", "is_correct": True}, {"text": "FaaS"}]),
    dict(code="sec-01", type="msq", module="Security", difficulty="medium",
         title="Handling secrets", marks=3, msq_scoring="partial",
         body_md="Which of these are acceptable ways to handle production secrets?",
         tags=["security", "secrets"],
         options=[{"text": "A managed secrets manager", "is_correct": True},
                  {"text": "Environment variables injected at deploy time", "is_correct": True},
                  {"text": "Committed to the repository"},
                  {"text": "Hardcoded in the Dockerfile"}]),
    dict(code="cicd-01", type="mcq", module="CI/CD", difficulty="easy",
         title="Pipeline order", marks=2,
         body_md="In a typical CI pipeline, which stage runs first?",
         tags=["cicd"],
         options=[{"text": "Deploy"}, {"text": "Build", "is_correct": True},
                  {"text": "Release"}, {"text": "Rollback"}]),
    dict(code="scr-01", type="programming", module="Scripting", difficulty="medium",
         title="Second largest number", marks=10, language="python",
         body_md=("Read N on the first line, then N integers.\n"
                  "Print the second largest distinct value.\n\n"
                  "If every value is the same, print that value."),
         starter_code="import sys\n\ndata = sys.stdin.read().split()\n",
         tags=["python", "algorithms"],
         test_cases=[
             dict(name="sample", stdin="5\n3 1 4 1 5\n", expected_stdout="4",
                  is_hidden=False, weight=1),
             dict(name="negatives", stdin="4\n-5 -1 -3 -2\n", expected_stdout="-2",
                  is_hidden=True, weight=1),
             dict(name="duplicates", stdin="4\n7 7 2 9\n", expected_stdout="7",
                  is_hidden=True, weight=1),
             dict(name="all equal", stdin="3\n5 5 5\n", expected_stdout="5",
                  is_hidden=True, weight=1),
         ]),
    dict(code="scr-02", type="programming", module="Scripting", difficulty="easy",
         title="Count matching lines", marks=6, language="bash",
         body_md="Read lines from stdin and print how many contain the word ERROR.",
         starter_code="#!/bin/bash\n",
         tags=["bash"],
         test_cases=[
             dict(name="sample", stdin="ok\nERROR disk\nfine\nERROR net\n",
                  expected_stdout="2", is_hidden=False, weight=1),
             dict(name="none", stdin="all\nis\nwell\n", expected_stdout="0",
                  is_hidden=True, weight=1),
         ]),
]

PRACTICAL = dict(
    code="prac-01", type="practical", module="Linux", difficulty="medium",
    title="Find the production secret", marks=10, per_candidate_flag=True,
    body_md=("You have a shell on a Linux machine.\n\n"
             "Somewhere on it a file contains the string `production-secret`. "
             "That file also holds your flag on the APP_TOKEN line.\n\n"
             "Find it and paste the flag below. Your flag is unique to you."),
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
    })
    exam_id = exam.json()["id"]
    section = api.post(f"/admin/exams/{exam_id}/sections",
                       json={"name": "Assessment", "position": 1}).json()["id"]
    for position, qid in enumerate(ids, start=1):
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

    print(f"\nSeeded exam #{exam_id} with {len(ids)} questions, published and assigned.")
    print(f"  Admin      {args.admin_email}")
    print(f"  Candidates asha@example.com / rahul@example.com  (CandPass12345)")
    print(f"  Open       {args.base}")
    api.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
