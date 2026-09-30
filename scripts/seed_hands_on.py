#!/usr/bin/env python3
"""The hands-on half of the bank, plus the form freshers fill in to register.

Three programming questions — palindrome, Fibonacci, prime — written so that the
candidate picks the language, because the tests compare what the program prints
and nothing else. Two Linux labs, each a real machine with a task that can only
be finished by doing the work. And one registration form that collects the
details a campus drive actually needs.

Every programming question carries a reference solution, and `--verify` runs it
against all of its own tests before you trust the question.

    python3 scripts/seed_hands_on.py --verify
"""
from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests"))

B = "basic"


def coding(title, statement, inp, out, constraints, tests, reference, tags,
           *, marks=10, minutes=15, explanation=""):
    """A language-neutral programming question with samples and hidden tests."""
    return dict(
        type="programming", difficulty=B, title=title, body_md=statement,
        input_format=inp, output_format=out, constraints=constraints,
        marks=marks, negative_percent=0, expected_time_minutes=minutes,
        explanation=explanation, tags=tags,
        time_limit_ms=2000, memory_mb=256,
        # Token comparison: a fresher's answer should not fail because of a
        # trailing space or a missing newline.
        compare_mode="tokens", partial_scoring=True,
        language_multipliers={"java": 2.0},
        reference_language="python", reference_solution=reference,
        allowed_languages=[],           # every runtime, including any added later
        test_cases=tests,
    )


def sample(name, stdin, expected):
    return {"name": name, "stdin": stdin, "expected_stdout": expected,
            "is_hidden": False, "weight": 0}


def hidden(name, stdin, expected, weight):
    return {"name": name, "stdin": stdin, "expected_stdout": expected,
            "is_hidden": True, "weight": weight}


# --------------------------------------------------------------- programming --
PALINDROME = coding(
    "Is the word a palindrome?",
    "A palindrome reads the same forwards and backwards: `level` does, `linux`\n"
    "does not.\n\n"
    "**Read one word and say whether it is a palindrome.**",
    "A single line containing a word `S` made of lowercase English letters.",
    "Print `YES` if `S` reads the same backwards, otherwise print `NO`.",
    "1 ≤ length of S ≤ 100",
    [sample("Reads the same both ways", "racecar", "YES"),
     sample("Does not", "devops", "NO"),
     hidden("Single letter", "a", "YES", 20),
     hidden("Two different letters", "ab", "NO", 20),
     hidden("Even length", "abba", "YES", 20),
     hidden("Odd length", "abcba", "YES", 20),
     hidden("Nearly a palindrome", "aab", "NO", 20)],
    's = input().strip()\nprint("YES" if s == s[::-1] else "NO")\n',
    ["dsa", "strings"],
    explanation="Compare the word with its reverse. Every language can do it in one "
                "line, and a loop over half the characters is just as acceptable. The "
                "cases that catch people are a single letter, which is a palindrome, and "
                "an even-length word.")

FIBONACCI = coding(
    "Print the Fibonacci series",
    "The Fibonacci series starts `0 1`, and every number after that is the sum of\n"
    "the two before it: 0, 1, 1, 2, 3, 5, 8, …\n\n"
    "**Read a number N and print the first N numbers of the series.**",
    "A single line containing the integer `N`.",
    "Print the first `N` Fibonacci numbers on one line, separated by single spaces.",
    "1 ≤ N ≤ 50",
    [sample("Just the first", "1", "0"),
     sample("The first seven", "7", "0 1 1 2 3 5 8"),
     hidden("Two", "2", "0 1", 20),
     hidden("Ten", "10", "0 1 1 2 3 5 8 13 21 34", 20),
     hidden("Twenty", "20",
            "0 1 1 2 3 5 8 13 21 34 55 89 144 233 377 610 987 1597 2584 4181", 30),
     hidden("Fifty, where the numbers get large", "50",
            "0 1 1 2 3 5 8 13 21 34 55 89 144 233 377 610 987 1597 2584 4181 6765 "
            "10946 17711 28657 46368 75025 121393 196418 317811 514229 832040 "
            "1346269 2178309 3524578 5702887 9227465 14930352 24157817 39088169 "
            "63245986 102334155 165580141 267914296 433494437 701408733 1134903170 "
            "1836311903 2971215073 4807526976 7778742049", 30)],
    "n = int(input())\na, b = 0, 1\nout = []\nfor _ in range(n):\n"
    "    out.append(str(a))\n    a, b = b, a + b\nprint(' '.join(out))\n",
    ["dsa", "loops"],
    explanation="Keep two numbers and move them along: the next is the sum, and the pair "
                "shifts. N = 1 must print only `0`, which is the case most first attempts "
                "get wrong. At N = 50 the numbers pass four billion, so a 32-bit integer "
                "type would overflow.")

PRIME = coding(
    "Is the number prime?",
    "A prime number has exactly two divisors: 1 and itself. 1 is **not** prime, and\n"
    "2 is the smallest prime.\n\n"
    "**Read a number N and say whether it is prime.**",
    "A single line containing the integer `N`.",
    "Print `PRIME` if N is a prime number, otherwise print `NOT PRIME`.",
    "1 ≤ N ≤ 1,000,000",
    [sample("A prime", "7", "PRIME"),
     sample("Not a prime", "9", "NOT PRIME"),
     hidden("One is not prime", "1", "NOT PRIME", 20),
     hidden("The smallest prime", "2", "PRIME", 20),
     hidden("An even number", "1000000", "NOT PRIME", 20),
     hidden("A large prime", "999983", "PRIME", 20),
     hidden("A square", "9409", "NOT PRIME", 20)],
    "n = int(input())\nif n < 2:\n    print('NOT PRIME')\nelse:\n"
    "    i = 2\n    prime = True\n    while i * i <= n:\n"
    "        if n % i == 0:\n            prime = False\n            break\n"
    "        i += 1\n    print('PRIME' if prime else 'NOT PRIME')\n",
    ["dsa", "numbers"],
    explanation="Checking divisors up to the square root is enough: if N has a divisor "
                "larger than its square root, the matching one is smaller. Dividing all "
                "the way to N still passes at this size, but the two cases that catch "
                "people are 1, which is not prime, and 2, which is.")

PROGRAMMING = [PALINDROME, FIBONACCI, PRIME]

# ---------------------------------------------------------------------- labs --
SETUP_BASICS = r"""#!/bin/bash
# Basic commands: navigate, list, read, and fix a permission you own.
#
# Root runs here without CAP_DAC_OVERRIDE, so it can only write where the
# permissions already allow. Anything in the candidate's home is created as the
# candidate; everything else is created while root still owns it.
set -euo pipefail

runuser -u candidate -- cp -a /etc/skel/. /home/candidate/ 2>/dev/null || true

mkdir -p /srv/ops/reports/january /srv/ops/reports/february \
         /srv/ops/reports/march /srv/ops/archive

for month in january march; do
    printf 'Nothing unusual in %s.\n' "$month" > "/srv/ops/reports/$month/summary.txt"
done
printf 'Old logs. Safe to delete.\n' > /srv/ops/archive/notes.txt
printf 'APP_TOKEN=FLAG{this_is_not_the_one}\n' > /srv/ops/archive/old_token.txt

# The file the candidate owns but cannot read until they say so.
printf 'Handover complete.\nAPP_TOKEN=%s\n' "$EXAM_FLAG" \
    > /srv/ops/reports/february/handover.txt
chmod 000 /srv/ops/reports/february/handover.txt
chown candidate:candidate /srv/ops/reports/february/handover.txt

runuser -u candidate -- tee /home/candidate/TASK.md >/dev/null <<'TASK'
# Task

Under `/srv/ops/reports` there are three month folders. One of them holds a file
called `handover.txt` that belongs to you — but right now not even you can read
it.

1. Find the file.
2. Give yourself permission to read it.
3. Read it, and paste the value on the `APP_TOKEN` line into the answer box.

The flag looks like FLAG{...} and is unique to you. There is a decoy elsewhere
on this machine; the one that counts is in `handover.txt`.

Useful: cd, ls -l, chmod, cat
TASK
"""

SETUP_SSH = r"""#!/bin/bash
# SSH: a key with the wrong permissions, and a server that will not accept it.
#
# Two constraints shape this script. The root filesystem is read-only, so the
# `ops` account is baked into the image and only its home is built here. And
# root runs without CAP_DAC_OVERRIDE, so it can only write where the permissions
# already allow: everything is created while root still owns it, the modes are
# set, and ownership is handed over last.
set -euo pipefail

runuser -u candidate -- cp -a /etc/skel/. /home/candidate/ 2>/dev/null || true

mkdir -p /srv/ops-home/.ssh /srv/sshd
printf 'Well done — you logged in as ops.\nAPP_TOKEN=%s\n' "$EXAM_FLAG" \
    > /srv/ops-home/flag.txt

# The key the candidate is given, deliberately world-readable.
runuser -u candidate -- mkdir -p /home/candidate/keys
runuser -u candidate -- ssh-keygen -q -t ed25519 -N '' -C ops@lab \
    -f /home/candidate/keys/ops_key
runuser -u candidate -- chmod 0644 /home/candidate/keys/ops_key
cat /home/candidate/keys/ops_key.pub > /srv/ops-home/.ssh/authorized_keys

# sshd runs as ops, not root: the container has no CAP_SYS_CHROOT, and the
# privilege-separation chroot a root sshd performs would fail. A user-mode sshd
# skips privsep and still accepts logins for the user running it.
ssh-keygen -q -t ed25519 -N '' -f /srv/sshd/host_ed25519_key
cat > /srv/sshd/sshd_config <<CONF
Port 2222
ListenAddress 127.0.0.1
HostKey /srv/sshd/host_ed25519_key
PidFile /srv/sshd/sshd.pid
UsePAM no
PasswordAuthentication no
PubkeyAuthentication yes
AuthorizedKeysFile /srv/ops-home/.ssh/authorized_keys
StrictModes yes
LogLevel QUIET
CONF

chmod 0600 /srv/ops-home/.ssh/authorized_keys /srv/ops-home/flag.txt \
           /srv/sshd/host_ed25519_key
chmod 0700 /srv/ops-home/.ssh
chown -R ops:ops /srv/ops-home /srv/sshd
runuser -u ops -- /usr/sbin/sshd -f /srv/sshd/sshd_config

runuser -u candidate -- tee /home/candidate/TASK.md >/dev/null <<'TASK'
# Task

An SSH service is running **on this same machine** — host `localhost` — on
**port 2222**, for the user `ops`. You have the private key at
`~/keys/ops_key`, but SSH will refuse to use it as it is.

1. Look at the key's permissions and fix them.
2. Log in as `ops` over SSH, to localhost, on port 2222, using that key.
3. Read `/srv/ops-home/flag.txt` and paste the value on the `APP_TOKEN` line
   into the answer box.

The flag looks like FLAG{...} and is unique to you. The file cannot be read
without logging in as `ops`.

The shape of the command is:

    ssh -p <port> -i <key> <user>@localhost

Useful: ls -l, chmod, ssh -i, ssh -p
TASK
"""

ENVIRONMENTS = [
    dict(name="lab-basic-commands", image="assessment/lab-linux:1",
         setup_script=SETUP_BASICS, network_enabled=False,
         cpu_limit=0.5, memory_mb=256, pids_limit=128, boot_timeout_seconds=45),
    dict(name="lab-ssh-login", image="assessment/lab-linux:1",
         setup_script=SETUP_SSH, network_enabled=False,
         cpu_limit=0.5, memory_mb=256, pids_limit=128, boot_timeout_seconds=60),
]


def lab(title, body, tags, environment_name, explanation, *, marks=10, minutes=15):
    return dict(type="practical", difficulty=B, title=title, body_md=body,
                marks=marks, negative_percent=0, expected_time_minutes=minutes,
                explanation=explanation, tags=tags,
                per_candidate_flag=True, _environment=environment_name)


LABS = [
    lab("Find the handover file and read it",
        "You have a shell on a machine that a colleague has just left.\n\n"
        "Under `/srv/ops/reports` there are three month folders. One of them holds a\n"
        "file called `handover.txt` that **belongs to you**, but has no permissions set\n"
        "at all — not even you can read it yet.\n\n"
        "**Find it, make it readable, and submit the `APP_TOKEN` value from inside.**\n\n"
        "The full task is also in `~/TASK.md` on the machine. There is a decoy token\n"
        "elsewhere on the filesystem; the one that counts is in `handover.txt`.",
        ["linux", "commands", "permissions"], "lab-basic-commands",
        "Three commands and a little navigation: `ls -l` around `/srv/ops/reports` to "
        "find the file with mode `----------`, `chmod u+r handover.txt` — the owner may "
        "always change a file's mode, even when they cannot read it — then `cat`. The "
        "decoy in `/srv/ops/archive` catches anyone who greps for APP_TOKEN without "
        "reading the task."),

    lab("Log in over SSH with the key you were given",
        "This machine runs an SSH service **on itself** — host `localhost`, port\n"
        "**2222** — for the user `ops`.\n\n"
        "You have been given the private key at `~/keys/ops_key`, but SSH refuses to\n"
        "use it as it is.\n\n"
        "**Fix what is wrong, log in as `ops` on localhost, read\n"
        "`/srv/ops-home/flag.txt` and submit the `APP_TOKEN` value.**\n\n"
        "The full task is also in `~/TASK.md`. The flag file cannot be read without\n"
        "logging in as `ops`.",
        ["linux", "ssh", "permissions"], "lab-ssh-login",
        "SSH ignores a private key that other users can read — `Permissions 0644 for "
        "'ops_key' are too open`. `chmod 600 ~/keys/ops_key`, then "
        "`ssh -p 2222 -i ~/keys/ops_key ops@localhost`, then read the file. The two "
        "things being tested are reading that error message and remembering that a "
        "non-default port needs `-p`."),
]

# ---------------------------------------------------------------------- form --
FRESHER_FORM = {
    "name": "Fresher registration details",
    "description": ("Collected once, when a candidate registers for the exam. The "
                    "resume and these details are what the interview panel reads "
                    "afterwards, so everything here is asked before the paper starts."),
    "is_active": True,
    "fields": [
        {"key": "full_name", "label": "Full name (as on your college records)",
         "type": "text", "required": True,
         "help_text": "We print this on the result sheet, so spell it the way your "
                      "documents do."},
        {"key": "personal_email", "label": "Personal email address",
         "type": "email", "required": True,
         "help_text": "Not your college address — you will lose access to that after "
                      "you graduate, and offers are sent here."},
        {"key": "phone", "label": "Mobile number", "type": "phone", "required": True,
         "help_text": "Ten digits, reachable on the day of the interview."},
        {"key": "date_of_birth", "label": "Date of birth", "type": "date",
         "required": True},
        {"key": "address", "label": "Current address", "type": "textarea",
         "required": True,
         "help_text": "Where you live now, with the city and the PIN code."},
        {"key": "home_city", "label": "Home town or city", "type": "text",
         "required": True},
        {"key": "college", "label": "College or university name", "type": "text",
         "required": True},
        {"key": "roll_number", "label": "College roll or enrolment number",
         "type": "text", "required": True},
        {"key": "degree", "label": "Degree", "type": "select", "required": True,
         "options": ["B.Tech / B.E.", "B.Sc.", "BCA", "M.Tech / M.E.", "M.Sc.",
                     "MCA", "Diploma", "Other"]},
        {"key": "branch", "label": "Branch or specialisation", "type": "text",
         "required": True,
         "help_text": "For example: Computer Science, Information Technology, "
                      "Electronics."},
        {"key": "current_year", "label": "Year of study you are in now",
         "type": "select", "required": True,
         "options": ["1st year", "2nd year", "3rd year", "4th year",
                     "Already graduated"]},
        {"key": "passing_year", "label": "Year of passing (graduation)",
         "type": "number", "required": True,
         "help_text": "The calendar year your degree finishes, for example 2027."},
        {"key": "cgpa", "label": "CGPA or percentage so far", "type": "text",
         "required": True,
         "help_text": "Write it as it appears on your marksheet, for example 8.2 CGPA "
                      "or 76%."},
        {"key": "backlogs", "label": "Do you have any active backlogs?",
         "type": "select", "required": True,
         "options": ["No", "Yes — one", "Yes — more than one"]},
        {"key": "skills", "label": "Tools and technologies you have actually used",
         "type": "textarea", "required": True,
         "help_text": "Be honest and specific: Linux, Git, Docker, Python, AWS — "
                      "whatever you have really touched, including in college "
                      "projects."},
        {"key": "projects", "label": "One project you can talk about for ten minutes",
         "type": "textarea", "required": True,
         "help_text": "What it did, what you built yourself, and what broke. This is "
                      "usually the first interview question."},
        {"key": "internship", "label": "Internship or training experience",
         "type": "textarea", "required": False,
         "help_text": "Where, how long, and what you worked on. Leave blank if none."},
        {"key": "github", "label": "GitHub or portfolio link", "type": "text",
         "required": False,
         "help_text": "Optional, but a repository we can open helps your case."},
        {"key": "linkedin", "label": "LinkedIn profile", "type": "text",
         "required": False},
        {"key": "relocate", "label": "Are you willing to relocate?", "type": "select",
         "required": True, "options": ["Yes", "No", "Depends on the location"]},
        {"key": "notice", "label": "Earliest date you can join", "type": "date",
         "required": True,
         "help_text": "If you are still studying, put the date after your final exams."},
        {"key": "resume", "label": "Resume (PDF)", "type": "file", "required": True,
         "help_text": "PDF preferred. The interview panel reads this alongside your "
                      "result."},
        {"key": "marksheet", "label": "Latest marksheet (PDF or image)",
         "type": "file", "required": False,
         "help_text": "Optional now, required before an offer is made."},
        {"key": "declaration",
         "label": "I confirm the details above are true and the exam is my own work",
         "type": "checkbox", "required": True},
    ],
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("API_BASE", "http://127.0.0.1:8001"))
    parser.add_argument("--admin-email", default=os.environ.get("ADMIN_EMAIL", "admin@example.com"))
    parser.add_argument("--admin-password",
                        default=os.environ.get("ADMIN_PASSWORD", "AdminPass12345"))
    parser.add_argument("--verify", action="store_true",
                        help="run each reference solution against its own tests")
    parser.add_argument("--skip-form", action="store_true")
    parser.add_argument("--update", action="store_true",
                        help="edit questions that already exist instead of adding more")
    args = parser.parse_args()

    os.environ["API_BASE"] = args.base
    import importlib, client
    importlib.reload(client)

    api = client.Api()
    if api.login(args.admin_email, args.admin_password).status_code != 200:
        print("Admin login failed.", file=sys.stderr)
        return 1

    failed = []

    # ------------------------------------------------------------ environments
    existing = {e["name"]: e["id"] for e in api.get("/admin/environments").json()}
    env_ids = {}
    for env in ENVIRONMENTS:
        if env["name"] in existing:
            r = api.put(f"/admin/environments/{existing[env['name']]}", json=env)
            env_ids[env["name"]] = existing[env["name"]]
            print(f"  environment {env['name']:<22} updated")
        else:
            r = api.post("/admin/environments", json=env)
            if r.status_code != 201:
                failed.append(("environment " + env["name"], r.status_code, r.text[:200]))
                continue
            env_ids[env["name"]] = r.json()["id"]
            print(f"  environment {env['name']:<22} created")

    # -------------------------------------------------------------- questions
    #
    # --update edits what is already there instead of adding it again. Task
    # wording gets corrected after someone sits the exam and says "it never told
    # me the hostname", and a second copy of the question is not the fix.
    existing = {q["title"]: q["id"] for q in api.get("/admin/questions").json()}
    created = []
    for spec in PROGRAMMING + LABS:
        body = dict(spec)
        name = body.pop("_environment", None)
        if name:
            body["environment_id"] = env_ids.get(name)

        known = existing.get(spec["title"])
        if known and args.update:
            body["code"] = ""          # a blank code keeps the one it already has
            r = api.put(f"/admin/questions/{known}", json=body)
            verb = "updated"
        elif known:
            print(f"  skipped (already there): {spec['title']}")
            continue
        else:
            r = api.post("/admin/questions", json=body)
            verb = "created"
        if r.status_code in (200, 201):
            created.append({**r.json(), "_verb": verb})
        else:
            failed.append((spec["title"], r.status_code, r.text[:300]))

    print(f"\n{len(created)} questions:")
    for q in created:
        print(f"  {q['code']:<16} {q['_verb']:<8} {q['type']:<12} "
              f"{q['marks']:>4g} marks   {q['title']}")

    # ---------------------------------------------------------------- the form
    if not args.skip_form:
        forms = {f["name"]: f["id"] for f in api.get("/admin/forms").json()}
        if FRESHER_FORM["name"] in forms:
            r = api.put(f"/admin/forms/{forms[FRESHER_FORM['name']]}", json=FRESHER_FORM)
            verb = "updated"
        else:
            r = api.post("/admin/forms", json=FRESHER_FORM)
            verb = "created"
        if r.status_code in (200, 201):
            form = r.json()
            required = sum(1 for f in form["fields"] if f["required"])
            print(f"\nForm {verb}: '{form['name']}' — {len(form['fields'])} fields, "
                  f"{required} required, id {form['id']}")
            print("  Attach it to an exam so registration cannot be completed without it.")
        else:
            failed.append(("form", r.status_code, r.text[:200]))

    # ------------------------------------------------------- verify references
    if args.verify:
        print("\nRunning each reference solution against its own tests:")
        for q in created:
            if q["type"] != "programming":
                continue
            r = api.post(f"/admin/questions/{q['id']}/verify")
            if r.status_code != 202:
                failed.append((q["code"] + " verify", r.status_code, r.text[:200]))
                continue
            job = r.json()["job_id"]
            state = {}
            for _ in range(120):
                state = api.get(f"/admin/questions/verify/{job}").json()
                if state["status"] in ("done", "failed"):
                    break
                time.sleep(1)
            ok = state.get("status") == "done" and state.get("passed") == state.get("total")
            print(f"  {q['code']:<16} {state.get('passed')}/{state.get('total')} tests"
                  f"   {'ok' if ok else 'FAILING'}")
            if not ok:
                for t in state.get("tests", []):
                    if not t["passed"]:
                        print(f"      {t['name']}: expected {t.get('expected','').strip()!r}, "
                              f"got {t.get('actual','').strip()!r}")
                failed.append((q["code"], "reference", "does not pass its own tests"))

    for what, code, body in failed:
        print(f"  REFUSED {code}  {what}: {body}", file=sys.stderr)
    api.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
