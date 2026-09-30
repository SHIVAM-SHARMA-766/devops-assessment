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
    cand, uid, email = fx.make_candidate(a, exam_id)
    fx.assign(a, exam_id, [uid]); fx.publish(a, exam_id)
    attempt = fx.start(cand, exam_id)

    first = cand.get(f"/candidate/attempts/{attempt}/time").json()["remaining_seconds"]
    time.sleep(4)
    second = cand.get(f"/candidate/attempts/{attempt}/time").json()["remaining_seconds"]
    check("the clock actually counts down", second < first, True)

    # Restarting is what a browser refresh plus "Start" would do.
    restart = fx.start(cand, exam_id)
    check("restarting returns the same attempt", restart, attempt)
    third = cand.get(f"/candidate/attempts/{attempt}/time").json()["remaining_seconds"]
    check("restarting does not reset the clock", third <= second, True)

    # A brand new session is a new browser entirely. It still needs the exam
    # code, because candidate sessions are scoped to one exam.
    fresh = Api()
    fx.sign_in(a, fresh, exam_id, email)
    fourth = fresh.get(f"/candidate/attempts/{attempt}/time").json()["remaining_seconds"]
    check("a new browser session sees the same clock", fourth <= third, True)
    fresh.close()

    section("the window caps the duration")
    from datetime import datetime, timedelta, timezone
    soon = datetime.now(timezone.utc) + timedelta(minutes=2)
    capped = fx.make_exam(a, [ids["mcq"]], duration_minutes=90,
                          ends_at=soon.isoformat().replace("+00:00", "Z"))
    c2, u2, _ = fx.make_candidate(a, capped)
    fx.assign(a, capped, [u2]); fx.publish(a, capped)
    att2 = fx.start(c2, capped)
    left = c2.get(f"/candidate/attempts/{att2}/time").json()["remaining_seconds"]
    check("an attempt cannot outlive the exam window", left <= 125, True)
    check("the candidate still gets the remaining window", left > 60, True)

    section("the window is a ceiling only when the exam says so")
    # The same 90 minute paper, the same two minutes of window left. With the
    # restriction off a latecomer keeps the full duration, which is the point of
    # the toggle: the window decides when people may start, not how long they get.
    loose = fx.make_exam(a, [ids["mcq"]], duration_minutes=90,
                         restrict_to_window=False,
                         ends_at=soon.isoformat().replace("+00:00", "Z"))
    c2b, u2b, _ = fx.make_candidate(a, loose)
    fx.assign(a, loose, [u2b]); fx.publish(a, loose)
    att2b = fx.start(c2b, loose)
    loose_left = c2b.get(f"/candidate/attempts/{att2b}/time").json()["remaining_seconds"]
    check("with the restriction off the full duration is given", loose_left > 5000, True)
    check("and the restricted exam still stops at the window", left <= 125, True)
    check("the setting is reported back", a.get(f"/admin/exams/{loose}").json()["restrict_to_window"], False)

    section("expiry closes and grades the attempt")
    short = fx.make_exam(a, [ids["mcq"]], duration_minutes=1)
    c3, u3, _ = fx.make_candidate(a, short)
    fx.assign(a, short, [u3]); fx.publish(a, short)
    att3 = fx.start(c3, short)
    c3.put(f"/candidate/attempts/{att3}/answers/{ids['mcq']}",
           json={"payload": {"option_id": ids["mcq_options"]["pwd"]}})

    # Expiry has to happen while the worker is busy, because the minute an exam
    # ends is the minute two hundred people submit code. The sweep used to run
    # between jobs on the same loop, so a grading backlog held every abandoned
    # attempt open until it cleared.
    busywork = a.post("/admin/questions", json={
        "type": "programming", "title": fx.unique("Busywork"), "marks": 10,
        "tags": ["dsa"], "body_md": "Print the sum.", "time_limit_ms": 2000,
        "reference_language": "java",
        "reference_solution": ("import java.util.*;public class Main{public static void "
                               "main(String[] a){Scanner s=new Scanner(System.in);"
                               "System.out.println(s.nextInt()+s.nextInt());}}"),
        "test_cases": [{"name": f"t{i}", "stdin": "2 3", "expected_stdout": "5",
                        "is_hidden": True, "weight": 100} for i in range(3)]}).json()
    for _ in range(2):
        a.post(f"/admin/questions/{busywork['id']}/verify")

    print("    (waiting ~65s for the attempt to expire, with the worker grading)")
    deadline = time.time() + 100
    state = ""
    while time.time() < deadline:
        state = c3.get(f"/candidate/attempts/{att3}/time").json()["status"]
        if state != "in_progress":
            break
        time.sleep(5)
    check("the attempt expires by itself, even with the queue busy", state, "expired")

    check("an expired attempt refuses new answers",
          c3.put(f"/candidate/attempts/{att3}/answers/{ids['mcq']}",
                 json={"payload": {"option_id": ids["mcq_options"]["pwd"]}}).status_code, 409)
    check("work done before expiry is still graded",
          a.get(f"/admin/attempts/{att3}").json()["attempt"]["final_score"], 2.0)

    monitor = a.get(f"/admin/exams/{short}/monitor").json()
    check("the invigilator sees it as completed", monitor["summary"]["completed"], 1)

    for c in (a, cand, c2, c3):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
