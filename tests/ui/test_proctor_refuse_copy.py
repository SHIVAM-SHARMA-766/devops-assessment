#!/usr/bin/env python3
"""Refusing a waiver tells the candidate something that is actually true.

When a candidate cannot share their camera and the invigilator decides they
still must, the canned reply used to say "try the browser's address bar to
allow it again". Over a plain-http connection the browser offers no such
control — there was never a permission prompt to re-open — so it was advice the
candidate could not act on, the same falsehood the gate itself stopped telling.
The invigilator cannot know the candidate's browser state from the monitor, so
the reply now points them at their own screen and keeps the human channel open.

Only the invigilator's half needs a browser here: the candidate's request is
made through the same API the gate posts to, and the message that comes back is
read through the API too, so there is no second browser or real camera to set up.
"""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")


def body(d):
    return d.find_element(By.TAG_NAME, "body").text


def press(d, label, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for b in d.find_elements(By.TAG_NAME, "button"):
            try:
                if label.lower() in b.text.strip().lower():
                    d.execute_script("arguments[0].click()", b)
                    return True
            except Exception:                                   # noqa: BLE001
                pass
        time.sleep(0.3)
    return False


def until(fn, timeout=30, step=0.5):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if fn():
                return True
        except Exception:                                       # noqa: BLE001
            pass
        time.sleep(step)
    return False


def admin_notes(a, att):
    msgs = a.get(f"/proctor/{att}/state").json()["messages"]
    return [m["text"] for m in msgs if m["from"] == "admin"]


def main():
    """Refusing a camera waiver sends honest copy, not dead address-bar advice"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"]], require_camera=True)
    cand, _, _ = fx.make_candidate(a, exam)
    fx.publish(a, exam)
    att = fx.start(cand, exam)

    # The candidate is stuck at the camera gate and rings the bell — the same
    # call the gate's "I cannot share" button makes.
    r = cand.post(f"/proctor/{att}/help",
                  json={"missing": ["camera"], "note": "This laptop has no webcam."})
    check("the request reaches the invigilator", r.status_code, 200)

    d = drv.browser(1300, 900)
    try:
        section("the invigilator opens the request and refuses the waiver")
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/exams/{exam}/monitor")
        check("the monitor shows someone waiting",
              until(lambda: "waiting to hear from you" in body(d)), True)
        check("the message panel opens", press(d, "Answer"), True)
        check("the refuse option is offered",
              until(lambda: "They must share it" in body(d)), True)
        check("refusing is possible", press(d, "They must share it"), True)

        section("the candidate is told something they can actually act on")
        check("a reply reaches the candidate",
              until(lambda: len(admin_notes(a, att)) >= 1), True)
        note = admin_notes(a, att)[-1].lower()
        check("it does not name a browser control that is absent over http",
              "address bar" not in note, True)
        check("it still says they must share it", "share it" in note, True)
        check("and points them at their own screen, true in every case",
              "on your screen" in note, True)
        check("with the human channel kept open", "tell me" in note, True)

        section("and the refusal is on the record")
        kinds = [e["type"] for e in a.get(f"/admin/attempts/{att}").json()["events"]]
        check("the refusal is audited on the attempt", "PROCTOR_REFUSED" in kinds, True)
    finally:
        d.quit(); cand.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
