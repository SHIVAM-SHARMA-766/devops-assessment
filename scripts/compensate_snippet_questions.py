#!/usr/bin/env python3
"""Put right the questions whose code snippet never reached the candidate.

A question can carry a snippet — a config file, some command output, the code it
asks about. It was authored, it showed in the admin preview, and it was then
left out of what the exam sent to the candidate. So "what does this print?"
arrived with nothing to read, and anyone who answered was guessing.

This awards full marks for those questions to everyone who **attempted** them.
Right or wrong does not matter: the question was unanswerable as served. Someone
who left it blank gets nothing, because they were not disadvantaged by a missing
snippet they never tried to read.

Nothing is deleted or overwritten in place. Each change goes through the same
review path a human override uses, so the original score is kept on the review
row, the reason is recorded, and it shows in the audit log.

    python3 scripts/compensate_snippet_questions.py --exam 149          # reports only
    python3 scripts/compensate_snippet_questions.py --exam 149 --apply
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests"))

THEORY = {"mcq", "msq", "short"}
REASON = ("Awarded in full: the question's code snippet was not sent to candidates, "
          "so it could not be answered as served. Given to everyone who attempted it.")


def attempted(answer: dict) -> bool:
    """Did they actually put something down?

    The same rule the grader uses for "unanswered", read from what the admin API
    reports: an empty payload, no option ticked, or empty text is not an attempt.
    """
    detail = answer.get("detail") or {}
    if detail.get("reason") == "unanswered":
        return False
    given = answer.get("given")
    if given in (None, "", "—"):
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("API_BASE", "http://127.0.0.1:8001"))
    parser.add_argument("--admin-email", default=os.environ.get("ADMIN_EMAIL", "admin@example.com"))
    parser.add_argument("--admin-password",
                        default=os.environ.get("ADMIN_PASSWORD", "AdminPass12345"))
    parser.add_argument("--exam", type=int, required=True)
    parser.add_argument("--apply", action="store_true",
                        help="without this, it only reports what it would do")
    args = parser.parse_args()

    os.environ["API_BASE"] = args.base
    import importlib, client
    importlib.reload(client)

    api = client.Api()
    if api.login(args.admin_email, args.admin_password).status_code != 200:
        print("Admin login failed.", file=sys.stderr)
        return 1

    # Which questions were served without the thing they were about.
    affected = {
        q["id"]: q for q in (api.get(f"/admin/questions/{row['id']}").json()
                             for row in api.get("/admin/questions").json())
        if q["type"] in THEORY and (q.get("snippet") or "").strip()
    }
    if not affected:
        print("No theory question in the bank carries a snippet — nothing to put right.")
        return 0

    print(f"{len(affected)} theory question(s) carried a snippet:")
    for q in affected.values():
        print(f"  {q['code']:<16} {q['marks']:g} marks   {q['title']}")

    monitor = api.get(f"/admin/exams/{args.exam}/monitor").json()
    rows = [c for c in monitor["candidates"] if c.get("attempt_id")]
    print(f"\n{len(rows)} attempt(s) on exam {args.exam}.\n")

    changed = skipped = untouched = 0
    for row in rows:
        detail = api.get(f"/admin/attempts/{row['attempt_id']}").json()
        for answer in detail["answers"]:
            if answer["question_id"] not in affected:
                continue
            if not attempted(answer):
                untouched += 1
                continue
            if answer["final_score"] >= answer["max_score"]:
                skipped += 1          # already full marks; nothing to award
                continue
            label = (f"  {row['name'][:24]:<24} {affected[answer['question_id']]['code']:<16} "
                     f"{answer['final_score']:g} → {answer['max_score']:g}")
            if args.apply:
                r = api.post(f"/admin/answers/{answer['answer_id']}/review",
                             json={"updated_score": answer["max_score"], "comment": REASON})
                if r.status_code != 200:
                    print(label + f"   FAILED {r.status_code} {r.text[:120]}", file=sys.stderr)
                    continue
            print(label)
            changed += 1

    verb = "awarded" if args.apply else "would be awarded"
    print(f"\n{changed} answer(s) {verb} full marks · {skipped} already full · "
          f"{untouched} left blank by the candidate")
    if not args.apply:
        print("Nothing was changed. Re-run with --apply.")
    api.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
