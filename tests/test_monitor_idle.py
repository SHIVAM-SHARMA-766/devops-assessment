#!/usr/bin/env python3
"""The monitor measures idleness from activity, so giving time does not hide it.

`idle_seconds` on a monitor row is the time since the candidate last did
something — a question visited or an answer saved — not time read off the
clock. That distinction is the whole point: an invigilator who gives a stuck
candidate ten more minutes moves when the attempt expires, not when they last
lifted a finger, and an idle count built on the remaining time would reset to
zero every time somebody was helped. The old heuristic inferred idleness from
how much of the duration was left, which this extension would have falsified.

Checks: the count starts near zero, climbs on its own, resets when the
candidate saves an answer, keeps climbing across a time extension (while the
remaining time jumps), and is absent for anyone not currently sitting the exam.
"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from client import admin, Api
from runner import check, section, run
import fixtures as fx


def row(a, exam, email):
    for r in a.get(f"/admin/exams/{exam}/monitor").json()["candidates"]:
        if r["email"] == email:
            return r
    raise AssertionError(f"no monitor row for {email}")


def main():
    """idle_seconds tracks real activity and survives a time extension"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"], ids["short"]])
    cand, _, email = fx.make_candidate(a, exam)
    waiter, _, waiter_email = fx.make_candidate(a, exam)   # assigned, never starts
    fx.publish(a, exam)

    att = fx.start(cand, exam)

    section("it starts near zero and climbs on its own")
    first = row(a, exam, email)["idle_seconds"]
    check("idle_seconds is reported for a live attempt", first is not None, True)
    check("and starts near zero", first < 5, True)
    time.sleep(4)
    check("it climbs with no activity", row(a, exam, email)["idle_seconds"] >= 3, True)

    section("saving an answer resets it")
    cand.put(f"/candidate/attempts/{att}/answers/{ids['mcq']}",
             json={"payload": {"option_id": ids["mcq_options"]["pwd"]}})
    check("activity drops the idle count back down",
          row(a, exam, email)["idle_seconds"] < 3, True)

    section("a time extension does not reset it")
    time.sleep(4)
    before = row(a, exam, email)
    a.post(f"/admin/attempts/{att}/extend", params={"minutes": 30, "reason": "stuck"})
    after = row(a, exam, email)
    check("the remaining time jumps by the minutes given",
          after["remaining_seconds"] - before["remaining_seconds"] > 25 * 60, True)
    check("but the idle count keeps counting from the last real activity",
          after["idle_seconds"] >= 3, True)

    section("it is absent when nobody is sitting the exam")
    check("a candidate who never started has no idle count",
          row(a, exam, waiter_email)["idle_seconds"], None)
    cand.post(f"/candidate/attempts/{att}/submit")
    check("a submitted attempt is finished, not idle",
          row(a, exam, email)["idle_seconds"], None)

    waiter.close(); cand.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
