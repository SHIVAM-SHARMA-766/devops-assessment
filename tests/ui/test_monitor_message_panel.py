#!/usr/bin/env python3
"""The invigilator's message panel on the live monitor.

It used to be a dialog over a dimmed backdrop, and a click anywhere outside it
closed it — throwing away whatever the invigilator was halfway through typing to
a candidate whose clock is running. It is now a side panel: the room stays in
view, a stray click outside does nothing, and it closes only on Close or Escape.

This drives the real monitor with one candidate sitting the exam, opens the
panel, types an unsent message, clicks well outside it, and checks the message
is still there — then that Escape closes it.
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

PANEL = "//aside[contains(@aria-label, 'Messages with')]"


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
    """A stray click outside the message panel must not lose an unsent message"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"], ids["short"]], require_camera=True,
                        require_fullscreen=False, shuffle_questions=False)
    fx.publish(a, exam)
    # One candidate, sitting the exam: the monitor then shows exactly one
    # "Message" button, so there is no ambiguity about which row we open.
    cand_api, _, email = fx.make_candidate(a, exam)
    fx.start(cand_api, exam)

    d = drv.browser(1500, 950)
    try:
        section("the monitor shows the candidate sitting the exam")
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/exams/{exam}/monitor")
        drv.wait_text(d, "In progress", timeout=25)

        section("the message panel opens from the candidate's row")
        check("there is a way to message them", press(d, "Message"), True)
        check("the panel opens",
              until(lambda: panel_open(d) and
                    "without leaving the paper" in d.find_element(By.XPATH, PANEL).text), True)

        section("it is a side panel, not a dialog over a dimmed page")
        # The project keeps this page free of dialogs on purpose (an invigilator
        # stands next to a running clock); the panel must not announce itself as
        # one, and the old full-screen dimmed backdrop must be gone.
        check("the panel is not a dialog",
              len(d.find_elements(By.CSS_SELECTOR,
                  "[role=dialog] input.input, [role=alertdialog] input.input")), 0)

        section("an unsent message survives a click outside the panel")
        box = d.find_element(By.XPATH, f"{PANEL}//input")
        box.send_keys("Your camera went dark for a moment — can you check it?")
        # Click far to the left, on the "Needs attention" card in the 320px left
        # column, well clear of the right-hand panel.
        heading = d.find_element(By.XPATH,
            "//*[normalize-space()='Needs attention']")
        d.execute_script("arguments[0].click()", heading)
        time.sleep(0.6)
        check("the panel is still open", panel_open(d), True)
        check("and the half-typed message is still there",
              d.find_element(By.XPATH, f"{PANEL}//input").get_attribute("value"),
              "Your camera went dark for a moment — can you check it?")
        drv.shot(d, "admin-monitor-message-panel")

        section("Escape closes it")
        d.find_element(By.XPATH, f"{PANEL}//input").send_keys(Keys.ESCAPE)
        check("the panel closes on Escape", until(lambda: not panel_open(d), timeout=8), True)
    finally:
        d.quit(); cand_api.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
