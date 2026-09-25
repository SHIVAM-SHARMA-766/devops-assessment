#!/usr/bin/env python3
"""
A 60-minute basic DevOps assessment: the paper you would actually put in front
of a fresher.

Everything here is levelled `basic` — a candidate who has used Linux, Git and a
cloud console for a few months should recognise all of it. Difficulty lives on
the question, so the same bank can later carry medium and advanced sets.

    python3 scripts/seed_basic_exam.py
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests"))
from client import Api  # noqa: E402

B = "basic"


def mcq(code, title, body, options, tags, marks=2, hint=None):
    return dict(code=code, type="mcq", difficulty=B, title=title, body_md=body,
                marks=marks, negative_marks=0.5, tags=tags, hint=hint,
                options=[{"text": t, "is_correct": c} for t, c in options])


def msq(code, title, body, options, tags, marks=3):
    return dict(code=code, type="msq", difficulty=B, title=title, body_md=body,
                marks=marks, msq_scoring="partial", tags=tags,
                options=[{"text": t, "is_correct": c} for t, c in options])


def short(code, title, body, answers, tags, marks=2, hint=None):
    return dict(code=code, type="short", difficulty=B, title=title, body_md=body,
                marks=marks, accepted_answers=answers, tags=tags, hint=hint)


QUESTIONS = [
    # ---------------------------------------------------------------- linux --
    mcq("b-lin-01", "Where am I?",
        "You have just opened a shell on an unfamiliar server.\n\n"
        "**Which command prints the directory you are currently in?**",
        [("ls", False), ("pwd", True), ("cd", False), ("whoami", False)],
        ["linux", "cli"], hint="Three letters: *print working directory*."),
    mcq("b-lin-02", "Reading a permission string",
        "```\n-rw-r--r-- 1 deploy ops 4096 Sep 24 10:12 app.conf\n```\n\n"
        "**Who can write to this file?**",
        [("Only the owner, deploy", True), ("Anyone in the ops group", False),
         ("Everyone", False), ("Nobody", False)],
        ["linux", "permissions"]),
    mcq("b-lin-03", "Following a live log",
        "A service is misbehaving and you want to watch its log as it is written.\n\n"
        "**Which command do you use?**",
        [("cat /var/log/app.log", False), ("tail -f /var/log/app.log", True),
         ("head /var/log/app.log", False), ("less /var/log/app.log", False)],
        ["linux", "logs"]),
    mcq("b-lin-04", "Making a script runnable",
        "```\n$ ./deploy.sh\nbash: ./deploy.sh: Permission denied\n```\n\n"
        "**What is the fix?**",
        [("chmod +x deploy.sh", True), ("chown deploy.sh", False),
         ("chmod 644 deploy.sh", False), ("Run it with cat", False)],
        ["linux", "permissions"]),
    msq("b-lin-05", "Finding a process",
        "You need to know whether nginx is running and on which port.\n\n"
        "**Select every command that could help.**",
        [("ps aux | grep nginx", True), ("ss -tlnp", True),
         ("systemctl status nginx", True), ("chmod nginx", False)],
        ["linux", "processes"]),
    short("b-lin-06", "Searching file contents",
        "**Which command searches for a string inside files?**\n\n"
        "Write the command name only.",
        ["grep"], ["linux", "cli"]),

    # ----------------------------------------------------------- networking --
    mcq("b-net-01", "The HTTPS port",
        "**Which port does HTTPS use by default?**",
        [("80", False), ("22", False), ("443", True), ("8080", False)],
        ["networking", "ports"]),
    mcq("b-net-02", "Reliable delivery",
        "You are choosing a transport protocol for a service that must not lose "
        "or reorder messages.\n\n**Which one gives you that?**",
        [("UDP", False), ("TCP", True), ("ICMP", False), ("ARP", False)],
        ["networking", "tcp"]),
    mcq("b-net-03", "What DNS does",
        "**What does DNS do?**",
        [("Turns a name into an IP address", True),
         ("Encrypts traffic between two hosts", False),
         ("Balances load across servers", False),
         ("Assigns IP addresses to new machines", False)],
        ["networking", "dns"]),
    mcq("b-net-04", "Reading a status code",
        "A request to your API comes back `404`.\n\n**What does that mean?**",
        [("The server could not find that path", True),
         ("The server crashed", False),
         ("You are not authenticated", False),
         ("The request was too large", False)],
        ["networking", "http"]),
    short("b-net-05", "The SSH port",
        "**Which port does SSH use by default?**\n\nWrite the number only.",
        ["22"], ["networking", "ports"]),

    # ------------------------------------------------------------------ git --
    mcq("b-git-01", "Staging a change",
        "You edited a file and want it included in your next commit.\n\n"
        "**Which command stages it?**",
        [("git add", True), ("git push", False), ("git stage --all", False),
         ("git commit", False)],
        ["git"]),
    mcq("b-git-02", "What a branch is for",
        "**Why would you create a branch?**",
        [("To work on a change without affecting main", True),
         ("To make a backup copy of the repository", False),
         ("To speed up cloning", False),
         ("To delete history you no longer want", False)],
        ["git", "branching"]),
    short("b-git-03", "Branch and switch in one step",
        "You are on `main` and want to start work on a new branch called "
        "`hotfix/login`, without running two commands.\n\n"
        "**Type the git command and its flag.** Do not include the branch name.",
        ["git checkout -b", "git switch -c"], ["git", "branching"],
        hint="There are two accepted answers: one uses `checkout`, the newer one `switch`."),
    mcq("b-git-04", "A merge conflict",
        "**What causes a merge conflict?**",
        [("Two branches changed the same lines differently", True),
         ("A branch is behind main", False),
         ("You forgot to pull before committing", False),
         ("The remote repository is unreachable", False)],
        ["git"]),

    # -------------------------------------------------------------- scripting --
    mcq("b-scr-01", "The shebang line",
        "```\n#!/bin/bash\n```\n\n**What is this first line for?**",
        [("It tells the system which interpreter to run the file with", True),
         ("It is a comment and does nothing", False),
         ("It makes the script executable", False),
         ("It imports the bash standard library", False)],
        ["scripting", "bash"]),
    mcq("b-scr-02", "Exit codes",
        "A command finished and `echo $?` printed `0`.\n\n**What does that tell you?**",
        [("It succeeded", True), ("It failed", False),
         ("It is still running", False), ("It produced no output", False)],
        ["scripting", "bash"]),

    # ---------------------------------------------------------------- docker --
    mcq("b-dok-01", "Image versus container",
        "```\n$ docker run -d --name web nginx:1.27\n```\n\n"
        "**What is the relationship between `nginx:1.27` and `web`?**",
        [("web is a running instance of the nginx:1.27 image", True),
         ("nginx:1.27 is a running instance of web", False),
         ("They are two names for the same thing", False),
         ("web is a copy of the image on disk", False)],
        ["docker", "containers"]),
    mcq("b-dok-02", "What a Dockerfile is",
        "**What does a Dockerfile contain?**",
        [("The steps used to build an image", True),
         ("The running processes inside a container", False),
         ("The container's log output", False),
         ("A list of containers to start together", False)],
        ["docker"]),

    # ----------------------------------------------------------------- cicd --
    mcq("b-ci-01", "Pipeline order",
        "**In a typical CI pipeline, which stage runs first?**",
        [("Build", True), ("Deploy", False), ("Release", False), ("Rollback", False)],
        ["cicd", "pipelines"]),
    mcq("b-ci-02", "Why CI exists",
        "**What problem does continuous integration solve?**",
        [("Problems are found soon after the code that caused them", True),
         ("It removes the need for tests", False),
         ("It makes builds run on the developer's machine", False),
         ("It guarantees zero-downtime deployment", False)],
        ["cicd"]),

    # ---------------------------------------------------------------- cloud --
    mcq("b-cld-01", "Service models",
        "Your team provisions virtual machines and is responsible for the "
        "operating system and everything above it. The provider handles the "
        "hardware and the hypervisor.\n\n**Which model is that?**",
        [("SaaS", False), ("PaaS", False), ("IaaS", True), ("FaaS", False)],
        ["cloud", "aws"]),
    mcq("b-cld-02", "Object storage",
        "**Which AWS service would you use to store files such as build artefacts?**",
        [("S3", True), ("EC2", False), ("IAM", False), ("VPC", False)],
        ["cloud", "aws"]),
    mcq("b-cld-03", "What IAM is for",
        "**What does IAM control?**",
        [("Who can do what in your cloud account", True),
         ("How virtual machines are sized", False),
         ("Which region a service runs in", False),
         ("How much you are billed", False)],
        ["cloud", "security"]),

    # -------------------------------------------------------------- security --
    msq("b-sec-01", "Handling production secrets",
        "A reviewer asks how your service will receive its database password in "
        "production.\n\n**Select every acceptable approach.**\n\n"
        "Partial credit: a wrong selection cancels a right one.",
        [("A managed secrets manager", True),
         ("Environment variables injected at deploy time", True),
         ("Committed to the repository", False),
         ("Hardcoded in the Dockerfile", False)],
        ["security", "secrets"]),
    mcq("b-sec-02", "What MFA adds",
        "**Why is multi-factor authentication stronger than a password alone?**",
        [("A stolen password is not enough on its own", True),
         ("It makes the password harder to guess", False),
         ("It encrypts the password in transit", False),
         ("It rotates the password automatically", False)],
        ["security"]),
    mcq("b-sec-03", "Least privilege",
        "**What does the principle of least privilege mean?**",
        [("Give each account only the access it needs to do its job", True),
         ("Give everyone read-only access", False),
         ("Use one shared admin account", False),
         ("Remove all access and grant it on request", False)],
        ["security"]),
]

PRACTICAL = dict(
    code="b-prac-01", type="practical", difficulty=B, marks=10,
    title="Find the production secret", per_candidate_flag=True,
    body_md=("You have a shell on a Linux machine with **no internet access**.\n\n"
             "Somewhere on the filesystem is a file containing the string "
             "`production-secret`. That same file holds your flag on the "
             "`APP_TOKEN` line.\n\n"
             "### What to do\n\n"
             "1. Find the file that contains `production-secret`\n"
             "2. Read the `APP_TOKEN` value out of it\n"
             "3. Paste that value into the answer box\n\n"
             "There are decoy files with the wrong flag, so check you have the "
             "right one. **Your flag is unique to you.**"),
    hint="`grep -r` searches file contents recursively. Send errors to /dev/null to quieten it.",
    tags=["linux", "grep", "find"],
)

PROGRAMMING = dict(
    code="b-prog-01", type="programming", difficulty=B, marks=10,
    title="Count the errors", time_limit_seconds=10,
    body_md=("Read lines from standard input and print **how many contain the "
             "word `ERROR`**.\n\n"
             "### Rules\n\n"
             "- The match is case sensitive: `error` does not count\n"
             "- Print only the number\n"
             "- Empty input prints `0`\n\n"
             "Answer in any language you like — your program is judged on what "
             "it prints. Run the examples before you submit."),
    hint="Read every line, test each one for the word, keep a count.",
    tags=["scripting", "text"],
    test_cases=[
        dict(name="Example 1", stdin="ok\nERROR disk\nfine\nERROR net\n",
             expected_stdout="2", is_hidden=False, weight=1),
        dict(name="Example 2", stdin="all\nis\nwell\n", expected_stdout="0",
             is_hidden=False, weight=1),
        dict(name="case sensitive", stdin="error one\nERROR two\n",
             expected_stdout="1", is_hidden=True, weight=1),
        dict(name="empty", stdin="", expected_stdout="0", is_hidden=True, weight=1),
    ],
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("WEB_BASE", "http://127.0.0.1:3000"))
    parser.add_argument("--admin-email", default=os.environ.get("ADMIN_EMAIL", "admin@example.com"))
    parser.add_argument("--admin-password", default=os.environ.get("ADMIN_PASSWORD", "AdminPass12345"))
    parser.add_argument("--minutes", type=int, default=60)
    args = parser.parse_args()

    os.environ["API_BASE"] = args.base
    import importlib, client
    importlib.reload(client)

    api = client.Api()
    if api.login(args.admin_email, args.admin_password).status_code != 200:
        print("Admin login failed.", file=sys.stderr)
        return 1

    env = api.post("/admin/environments", json={
        "name": "linux-basic", "image": "assessment/lab-linux:1",
        "network_enabled": False, "cpu_limit": 0.5, "memory_mb": 256})
    env_id = env.json()["id"] if env.status_code == 201 else next(
        e["id"] for e in api.get("/admin/environments").json() if e["name"] == "linux-basic")

    specs = QUESTIONS + [dict(PRACTICAL, environment_id=env_id), PROGRAMMING]
    ids = []
    for spec in specs:
        r = api.post("/admin/questions", json=spec)
        if r.status_code == 201:
            ids.append(r.json()["id"])
        elif r.status_code == 409:
            match = next((q for q in api.get(f"/admin/questions?search={spec['title']}").json()
                          if q["code"] == spec["code"]), None)
            if match:
                ids.append(match["id"])
        else:
            print(f"  {spec['code']}: {r.text[:140]}", file=sys.stderr)
    print(f"  {len(ids)} basic questions in the bank")

    exam = api.post("/admin/exams", json={
        "title": "DevOps Fresher — Basic Assessment",
        "description": "Linux, networking, Git, scripting, Docker, cloud and security. "
                       "One practical task and one programming question.",
        "duration_minutes": args.minutes, "max_attempts": 1, "passing_percent": 50.0,
        "require_fullscreen": True, "show_results_to_candidate": False,
        "shuffle_questions": True, "shuffle_options": True,
    })
    exam_id = exam.json()["id"]

    theory = api.post(f"/admin/exams/{exam_id}/sections",
                      json={"name": "Written", "position": 1}).json()["id"]
    practical = api.post(f"/admin/exams/{exam_id}/sections",
                         json={"name": "Hands-on", "position": 2}).json()["id"]
    written_types = {"mcq", "msq", "short"}
    for position, (qid, spec) in enumerate(zip(ids, specs), start=1):
        api.post(f"/admin/exams/{exam_id}/questions", json={
            "question_id": qid,
            "section_id": theory if spec["type"] in written_types else practical,
            "position": position})

    # More written questions on the exam than any one candidate sees, so two
    # people sitting together do not get the same paper.
    api.put(f"/admin/exams/{exam_id}/pool", json={"mcq": 14, "msq": 1, "short": 2})

    api.post(f"/admin/exams/{exam_id}/status?status_value=live")
    api.post(f"/admin/exams/{exam_id}/registration?open=true")
    code = api.get(f"/admin/exams/{exam_id}").json()["registration_code"]
    pool = api.get(f"/admin/exams/{exam_id}/pool").json()

    print(f"\n'{exam.json()['title']}' is live.")
    print(f"  Duration   {args.minutes} minutes")
    print(f"  Paper      {pool['total_served']} questions drawn from {pool['total_available']}")
    print(f"  Exam code  {code}")
    print(f"\n  Candidates register at {args.base}/register with that code.")
    api.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
