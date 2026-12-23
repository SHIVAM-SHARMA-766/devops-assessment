#!/usr/bin/env python3
"""The editor's keyboard shortcuts honour the same guards as its buttons.

Ctrl+S saves; Ctrl+Enter is "save and write another". But the button for the
second only renders for a NEW question, and both Save buttons disable while a
question is frozen (part of a live exam). The keydown handler ignored both
facts:

  * Ctrl+Enter on a SAVED question still ran the write-another flow — it saved,
    then blanked the editor into a new-question form while the URL still pointed
    at the saved question, so the next save would overwrite it.
  * Ctrl+S / Ctrl+Enter on a FROZEN question still hit the server (which refuses
    with a 409), while the buttons sat disabled.

The handler now returns early when frozen and gates Ctrl+Enter on isNew. Ctrl+S
on a saved question still saves (so we know the keydown really reaches React).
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
from selenium.webdriver.common.action_chains import ActionChains

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")

MARKER = "Keyboard edit marker CWD"
FROZEN = "It is frozen so an edit can't reach anyone mid-exam"


def title_input(d):
    return d.find_element(By.XPATH, "//input[@placeholder='Current working directory']")


def chord(d, *keys):
    a = ActionChains(d).key_down(Keys.CONTROL)
    for k in keys:
        a = a.send_keys(k)
    a.key_up(Keys.CONTROL).perform()


def open_editor(d, qid):
    d.get(f"{drv.BASE}/admin/questions/{qid}")
    drv.wait_text(d, "Scoring", timeout=25)
    time.sleep(0.4)


def main():
    """Ctrl+Enter is inert on a saved question; Ctrl+S still saves; both inert when frozen"""
    a = admin()
    ids = fx.make_questions(a)
    free = ids["mcq"]
    frozen = ids["msq"]
    original = a.get(f"/admin/questions/{free}").json()["title"]

    # A frozen question: part of a live exam, no attempts started.
    exam = fx.make_exam(a, [frozen])
    fx.publish(a, exam)
    check("the frozen question really is in use", a.get(f"/admin/questions/{frozen}").json()["in_use"], True)

    d = drv.browser(1400, 1000)
    try:
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)

        section("Ctrl+S on a FROZEN question does nothing — no error banner")
        open_editor(d, frozen)
        check("the frozen banner is shown", FROZEN in d.page_source, True)
        chord(d, "s")
        time.sleep(0.6)
        check("no error banner was raised", len(d.find_elements(By.CSS_SELECTOR, "[role=alert]")), 0)
        check("still on the editor, not navigated", "Scoring" in d.page_source, True)
        drv.shot(d, "question-editor-frozen-ctrl-s-inert")

        section("Ctrl+Enter on a SAVED question does not reset the editor")
        open_editor(d, free)
        box = title_input(d)
        box.clear()
        box.send_keys(MARKER)
        chord(d, Keys.ENTER)
        time.sleep(0.6)
        check("title field keeps the edit (editor not blanked)",
              title_input(d).get_attribute("value"), MARKER)
        check("still on the editor", "Scoring" in d.page_source, True)
        # Nothing was saved: the write-another flow never ran.
        check("the question was not saved by Ctrl+Enter",
              a.get(f"/admin/questions/{free}").json()["title"], original)

        section("Ctrl+S on the saved question saves and leaves (keydown really fires)")
        chord(d, "s")
        # save() succeeds -> onSaved() navigates back to the bank.
        for _ in range(30):
            if "/admin/questions" in d.current_url and not d.current_url.rstrip("/").endswith(str(free)):
                break
            time.sleep(0.3)
        check("Ctrl+S saved the edit to the server",
              a.get(f"/admin/questions/{free}").json()["title"], MARKER)
        drv.shot(d, "question-editor-ctrl-s-saved")
    finally:
        d.quit()


if __name__ == "__main__":
    sys.exit(run(main))
