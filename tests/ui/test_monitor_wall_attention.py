#!/usr/bin/env python3
"""Wall mode says how many need attention, and does not call the list "Latest".

The wall's one line used to read "Latest: <name>", but the attention list is in
no time order — it is built by walking the roster — so "Latest" was a claim the
data could not support. It now says how many need a walk over and names the most
serious of them (a flag before a warning), which is the one to deal with first.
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


def flag(cand, att):
    # Three integrity events trips the default flag threshold, with no
    # auto-submit, so the candidate stays in progress AND flagged.
    for t in ("TAB_SWITCH", "TAB_SWITCH", "FULLSCREEN_EXIT"):
        cand.post(f"/candidate/attempts/{att}/events", json={"type": t})


def main():
    """Wall mode counts who needs attention and names the most serious"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"]])          # defaults: flag at 3, no auto-submit
    c1, _, e1 = fx.make_candidate(a, exam)
    c2, _, e2 = fx.make_candidate(a, exam)
    fx.publish(a, exam)

    att1 = fx.start(c1, exam); flag(c1, att1)
    att2 = fx.start(c2, exam); flag(c2, att2)

    names = {r["email"]: r["name"] for r in
             a.get(f"/admin/exams/{exam}/monitor").json()["candidates"]}
    check("both candidates are flagged",
          a.get(f"/admin/exams/{exam}/monitor").json()["summary"]["flagged"], 2)

    d = drv.browser(1400, 950)
    try:
        section("the wall summarises attention honestly")
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/exams/{exam}/monitor")
        drv.wait_text(d, "Wall mode", timeout=25)
        drv.click_text(d, "Wall mode")
        check("the wall opens", until(lambda: "LIVE" in d.find_element(By.TAG_NAME, "body").text), True)
        wall = d.find_element(By.TAG_NAME, "body").text

        check("it counts both, not one", "2 need attention" in wall, True)
        check("it does not claim the list is time-ordered", "Latest" not in wall, True)
        check("it says why (a flag)", "flagged" in wall, True)
        check("and names one of the flagged candidates",
              names[e1] in wall or names[e2] in wall, True)
        drv.shot(d, "admin-monitor-wall-attention")
    finally:
        d.quit(); c1.close(); c2.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
