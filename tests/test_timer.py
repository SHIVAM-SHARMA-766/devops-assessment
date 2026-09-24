#!/usr/bin/env python3
"""Timer authority: the server owns the clock, not the browser."""
import sys, time
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def main():
    """Server-authoritative timer and auto-expiry"""
    a = admin()
    ids = fx.make_questions(a)

    section("a refresh cannot buy more time")
    exam_id = fx.make_exam(a, [ids["mcq"]], duration_minutes=90)
    cand, uid, _ = fx.make_candidate(a)
    fx.assign(a, exam_id, [uid]); fx.publish(a, exam_id)
    attempt = cand.post(f"/candidate/exams/{exam_id}/start").json()["attempt_id"]

    first = cand.get(f"/candidate/attempts/{attempt}/time").json()["remaining_seconds"]
    time.sleep(4)
    second = cand.get(f"/candidate/attempts/{attempt}/time").json()["remaining_seconds"]
    check("the clock actually counts down", second < first, True)

    # Restarting is what a browser refresh plus "Start" would do.
    restart = cand.post(f"/candidate/exams/{exam_id}/start").json()["attempt_id"]
    check("restarting returns the same attempt", restart, attempt)
    third = cand.get(f"/candidate/attempts/{attempt}/time").json()["remaining_seconds"]
    check("restarting does not reset the clock", third <= second, True)

    # A brand new session is a new browser entirely.
    fresh = Api()
    fresh.login(_, "CandPass12345")
    fourth = fresh.get(f"/candidate/attempts/{attempt}/time").json()["remaining_seconds"]
    check("a new browser session sees the same clock", fourth <= third, True)
    fresh.close()

    section("the window caps the duration")
    from datetime import datetime, timedelta, timezone
    soon = datetime.now(timezone.utc) + timedelta(minutes=2)
    capped = fx.make_exam(a, [ids["mcq"]], duration_minutes=90,
                          ends_at=soon.isoformat().replace("+00:00", "Z"))
    c2, u2, _ = fx.make_candidate(a)
    fx.assign(a, capped, [u2]); fx.publish(a, capped)
    att2 = c2.post(f"/candidate/exams/{capped}/start").json()["attempt_id"]
    left = c2.get(f"/candidate/attempts/{att2}/time").json()["remaining_seconds"]
    check("an attempt cannot outlive the exam window", left <= 125, True)
    check("the candidate still gets the remaining window", left > 60, True)

    section("expiry closes and grades the attempt")
    short = fx.make_exam(a, [ids["mcq"]], duration_minutes=1)
    c3, u3, _ = fx.make_candidate(a)
    fx.assign(a, short, [u3]); fx.publish(a, short)
    att3 = c3.post(f"/candidate/exams/{short}/start").json()["attempt_id"]
    c3.put(f"/candidate/attempts/{att3}/answers/{ids['mcq']}",
           json={"payload": {"option_id": ids["mcq_options"]["pwd"]}})

    print("    (waiting ~65s for the attempt to expire)")
    deadline = time.time() + 100
    state = ""
    while time.time() < deadline:
        state = c3.get(f"/candidate/attempts/{att3}/time").json()["status"]
        if state != "in_progress":
            break
        time.sleep(5)
    check("the attempt expires by itself", state, "expired")

    check("an expired attempt refuses new answers",
          c3.put(f"/candidate/attempts/{att3}/answers/{ids['mcq']}",
                 json={"payload": {"option_id": ids["mcq_options"]["pwd"]}}).status_code, 409)
    result = c3.get(f"/candidate/attempts/{att3}/result").json()
    check("work done before expiry is still graded", result["score"], 2.0)

    monitor = a.get(f"/admin/exams/{short}/monitor").json()
    check("the invigilator sees it as completed", monitor["summary"]["completed"], 1)

    for c in (a, cand, c2, c3):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
