#!/usr/bin/env python3
"""Closing a live exam blocks new starts but lets current sitters finish.

The admin "Close exam" button used to promise "Nobody will be able to start or
continue after closing." The first half is true — a closed exam refuses new
starts (and registration). The second half is not: a candidate who was already
mid-attempt keeps their attempt. `_enforce_live` gates saves on the ATTEMPT's
status and the clock, not on the exam's, and the state/time polls carry no
"exam closed" signal, so an in-progress candidate goes on saving and submitting
after a close exactly as before.

That graceful-finish is the right behaviour — a hard stop would strand a
candidate mid-answer with no submission — so this locks it as the contract the
confirmation now describes honestly, rather than changing it.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from client import admin
from runner import check, section, run
import fixtures as fx


def main():
    """A close lets in-progress candidates finish, but turns new starts away"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"], ids["short"]])
    fx.publish(a, exam)
    a.post(f"/admin/exams/{exam}/registration", params={"open": True})

    # One candidate is mid-exam when it closes; another is signed in but has not
    # started yet. Both are set up while the exam is still live.
    sitting, _, _ = fx.make_candidate(a, exam)
    attempt = fx.start(sitting, exam)
    latecomer, _, _ = fx.make_candidate(a, exam)

    section("admin closes the live exam")
    r = a.post(f"/admin/exams/{exam}/status", params={"status_value": "closed"})
    check("close accepted", r.status_code, 200)
    check("exam is now closed", a.get(f"/admin/exams/{exam}").json()["status"], "closed")

    section("a candidate already in progress keeps going")
    r = sitting.put(f"/candidate/attempts/{attempt}/answers/{ids['mcq']}",
                    json={"payload": {}, "state": "visited"})
    check("their save still succeeds after the close", r.status_code, 200)
    r = sitting.post(f"/candidate/attempts/{attempt}/submit")
    check("and they can submit their paper", r.status_code, 200)

    section("but nobody can start once it is closed")
    latecomer.post(f"/candidate/exams/{exam}/acknowledge")
    r = latecomer.post(f"/candidate/exams/{exam}/start")
    check("a new start is refused", r.status_code, 403)


if __name__ == "__main__":
    sys.exit(run(main))
