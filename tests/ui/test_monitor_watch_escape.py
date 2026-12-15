#!/usr/bin/env python3
"""Leaving the live-view panel with the keyboard.

Opening "Watch" on the monitor drops the invigilator into a full-screen live
view. Every other overlay in the product closes on Escape; this one only had a
mouse way out, and a keyboard user landed nowhere on arrival. Now it focuses its
own way out and closes on Escape.

The panel opens and waits for the candidate's browser whether or not a second
browser is actually sending video, so this needs only the invigilator's side:
one candidate sitting the exam, "Watch", and the keyboard.
"""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")

PANEL = "//*[contains(@aria-label, 'Live view of')]"


def panel_open(d):
    return len(d.find_elements(By.XPATH, PANEL)) > 0


def press(d, label, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for b in d.find_elements(By.TAG_NAME, "button"):
            try:
                if label.lower() in b.text.strip().lower():
                    d.execute_script("arguments[0].click()", b)
                    return True
            except Exception:                                   # noqa: BLE001
                pass
        time.sleep(0.4)
    return False


def until(fn, timeout=25, step=0.5):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if fn():
                return True
        except Exception:                                       # noqa: BLE001
            pass
        time.sleep(step)
    return False


def main():
    """The live-view panel focuses its way out and closes on Escape"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"], ids["short"]], require_camera=True,
                        require_fullscreen=False, shuffle_questions=False)
    fx.publish(a, exam)
    cand_api, _, _ = fx.make_candidate(a, exam)
    fx.start(cand_api, exam)

    d = drv.browser(1500, 950)
    try:
        section("the monitor offers a live view of the candidate")
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/exams/{exam}/monitor")
        drv.wait_text(d, "In progress", timeout=25)
        check("there is a Watch button", press(d, "Watch"), True)

        section("the live-view panel opens and takes over the page")
        check("the panel opens",
              until(lambda: panel_open(d) and
                    "Back to the monitor" in d.find_element(By.XPATH, PANEL).text), True)
        # Nothing is sent from a candidate browser here, so it sits waiting —
        # which is exactly the state a keyboard user must be able to leave.
        check("it is waiting for the candidate's browser",
              "Waiting for the candidate's browser" in d.find_element(By.XPATH, PANEL).text, True)

        section("a keyboard user lands on the way out")
        active = d.switch_to.active_element
        check("focus is on 'Back to the monitor'",
              "Back to the monitor" in (active.text or ""), True)

        section("Escape leaves the live view")
        active.send_keys(Keys.ESCAPE)
        check("the panel closes", until(lambda: not panel_open(d), timeout=8), True)
        check("and the monitor is back",
              until(lambda: any("Wall mode" in b.text for b in
                    d.find_elements(By.TAG_NAME, "button"))), True)
        drv.shot(d, "admin-monitor-watch-escaped")
    finally:
        d.quit(); cand_api.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
