#!/usr/bin/env python3
"""The paper itself: a 90-minute fresher assessment built from the bank.

Nothing here is a fixed list of questions. Each module contributes a row —
"two multiple-choice from Linux", "one short answer from Docker" — and the
server draws a different set for every candidate from the questions that match.
Two people sitting side by side get different papers from the same blueprint,
which is the only thing that makes a hall of two hundred workable.

    python3 scripts/seed_fresher_exam.py                 # build it, leave it draft
    python3 scripts/seed_fresher_exam.py --publish       # and make it live
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests"))

MODULES = ["linux", "networking", "git", "scripting", "ci-cd", "docker", "cloud", "security"]

# Per module: two of the five multiple-choice, one of the two multi-select, one
# of the two short answers. Then one lab of the two and one programming question
# of the three, for everybody.
#
#   theory     8 x (2x1 + 1x2 + 1x2) = 48 marks over 32 questions, ~48 min
#   practical  10 + 10               = 20 marks over  2 questions, ~30 min
#
# 78 minutes of expected work in a 90 minute paper: enough slack for a fresher
# who reads slowly, not enough to sit and browse.
ROWS = (
    [{"tags": [m], "type": "mcq", "level": "basic", "pick_count": 5,
      "serve_count": 2, "marks": 1} for m in MODULES] +
    [{"tags": [m], "type": "msq", "level": "basic", "pick_count": 2,
      "serve_count": 1, "marks": 2} for m in MODULES] +
    [{"tags": [m], "type": "short", "level": "basic", "pick_count": 2,
      "serve_count": 1, "marks": 2} for m in MODULES] +
    [{"tags": ["linux"], "type": "practical", "level": "basic", "pick_count": 2,
      "serve_count": 1, "marks": 10},
     {"tags": ["dsa"], "type": "programming", "level": "basic", "pick_count": 3,
      "serve_count": 1, "marks": 10}]
)

EXAM = {
    "title": "DevOps Fresher Assessment",
    "description": (
        "Eight short sections — Linux, networking, Git, scripting, CI/CD, Docker, cloud "
        "and security — followed by two hands-on questions: one task on a real Linux "
        "machine, and one programming question you may answer in Python, JavaScript, "
        "Java or Bash.\n\n"
        "Everything is auto-marked. A wrong multiple-choice answer costs a quarter of "
        "its marks; leaving one blank costs nothing, so answer only what you know."
    ),
    "duration_minutes": 90,
    "max_attempts": 1,
    "passing_percent": 50.0,
    "shuffle_questions": True,
    "shuffle_options": True,
    "allow_navigation": True,
    "show_results_to_candidate": False,
    "reveal_correct_answers": False,
    "negative_marking": True,
    # The window is a hard ceiling: someone who starts late gets what is left of
    # it rather than pushing the hall's finish time out.
    "restrict_to_window": True,
    "require_fullscreen": True,
    "violation_warn_at": 1,
    "violation_flag_at": 3,
    "violation_autosubmit_at": 0,
    # Registration stays shut until someone opens it deliberately.
    "registration_open": False,
    "freshness_exams": 0,
    "skip_retaker_seen": True,
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("API_BASE", "http://127.0.0.1:8001"))
    parser.add_argument("--admin-email", default=os.environ.get("ADMIN_EMAIL", "admin@example.com"))
    parser.add_argument("--admin-password",
                        default=os.environ.get("ADMIN_PASSWORD", "AdminPass12345"))
    parser.add_argument("--title", default=EXAM["title"])
    parser.add_argument("--minutes", type=int, default=EXAM["duration_minutes"])
    parser.add_argument("--form", default="Fresher registration details",
                        help="registration form to attach, or '' for none")
    parser.add_argument("--publish", action="store_true",
                        help="make the exam live (registration still stays closed)")
    args = parser.parse_args()

    os.environ["API_BASE"] = args.base
    import importlib, client
    importlib.reload(client)

    api = client.Api()
    if api.login(args.admin_email, args.admin_password).status_code != 200:
        print("Admin login failed.", file=sys.stderr)
        return 1

    body = dict(EXAM, title=args.title, duration_minutes=args.minutes)
    if args.form:
        forms = {f["name"]: f["id"] for f in api.get("/admin/forms").json()}
        if args.form not in forms:
            print(f"No registration form called '{args.form}'. "
                  f"Run seed_hands_on.py first, or pass --form ''.", file=sys.stderr)
            return 1
        body["form_id"] = forms[args.form]

    r = api.post("/admin/exams", json=body)
    if r.status_code != 201:
        print(f"Could not create the exam: {r.status_code} {r.text[:300]}", file=sys.stderr)
        return 1
    exam = r.json()
    exam_id = exam["id"]

    r = api.put(f"/admin/exams/{exam_id}/rows",
                json={"rows": ROWS, "freshness_exams": EXAM["freshness_exams"],
                      "skip_retaker_seen": EXAM["skip_retaker_seen"]})
    if r.status_code != 200:
        print(f"Blueprint refused: {r.status_code} {r.text[:300]}", file=sys.stderr)
        return 1

    filled = api.post(f"/admin/exams/{exam_id}/rows/autofill").json()
    state = api.get(f"/admin/exams/{exam_id}/rows").json()

    short_rows = [row for row in state["rows"] if row["problems"]]
    shape = state["shape"]

    print(f"\n'{exam['title']}' — exam {exam_id}")
    print(f"  {len(state['rows'])} rows, {filled['added']} questions shortlisted")
    print(f"  each candidate sits {shape['question_count']} questions "
          f"worth {shape['marks']:g} marks")
    print(f"  expected effort {shape['effort_minutes']} min of {args.minutes} min")
    print(f"  two candidates share about {shape['overlap']} of their questions")
    for part, bucket in sorted(shape["parts"].items()):
        print(f"    {part:<10} {bucket['questions']:>2} questions  "
              f"{bucket['marks']:>4g} marks  from {bucket['rows']} rows")

    if short_rows:
        print("\n  rows that still need attention:")
        for row in short_rows:
            print(f"    {row['tags']} {row['type']}: {'; '.join(row['problems'])}")

    if args.publish:
        r = api.post(f"/admin/exams/{exam_id}/status?status_value=live")
        if r.status_code != 200:
            print(f"\nPublishing refused: {r.status_code} {r.text[:300]}", file=sys.stderr)
            return 1
        exam = api.get(f"/admin/exams/{exam_id}").json()
        print(f"\n  status      {exam['status']}")
        print(f"  exam code   {exam['registration_code']}")
        print(f"  registration is {'open' if exam['registration_open'] else 'closed'} — "
              f"open it when the drive starts")
    else:
        print("\n  status      draft (pass --publish to make it live)")

    api.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
