#!/usr/bin/env python3
"""The question editor's "frozen while live" guard actually fires.

A question that is part of a live exam (or one still being sat) must not be
editable: an edit to the bank copy would change what that exam is serving, mid
exam. The editor has always had the guard — a warning banner and disabled Save
buttons — but it keyed on `in_use`, and the page loaded the question by scanning
the list endpoint, which never computes `in_use`. So the guard never fired: an
author could open an in-use question with every Save enabled and no warning, and
only meet the server's 409 after spending the time on the edit.

The page now fetches the single question, which does compute `in_use`, so the
banner shows and Save is disabled before a keystroke is spent.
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

FROZEN = "It is frozen so an edit can't reach anyone mid-exam"


def save_buttons(d):
    """Every Save button on the page (header and footer both carry them)."""
    return d.find_elements(
        By.XPATH,
        "//button[normalize-space()='Save changes' or normalize-space()='Save draft']",
    )


def open_editor(d, qid):
    d.get(f"{drv.BASE}/admin/questions/{qid}")
    # The Scoring section renders for every type once the question has loaded.
    drv.wait_text(d, "Scoring", timeout=25)
    time.sleep(0.4)


def main():
    """An in-use question opens frozen; a free one opens editable"""
    a = admin()
    ids = fx.make_questions(a)
    mcq = ids["mcq"]

    section("backend truth: a free question is not in use")
    one = a.get(f"/admin/questions/{mcq}").json()
    check("single-fetch reports in_use False while free", one["in_use"], False)

    d = drv.browser(1400, 1000)
    try:
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)

        section("a free question opens editable — no frozen banner, Save enabled")
        open_editor(d, mcq)
        check("no frozen banner on a free question", FROZEN not in d.page_source, True)
        free_btns = save_buttons(d)
        check("there are Save buttons", len(free_btns) > 0, True)
        check("every Save button is enabled", all(b.is_enabled() for b in free_btns), True)
        drv.shot(d, "question-editor-free-editable")

        section("put the question into a live exam")
        exam = fx.make_exam(a, [mcq])
        fx.publish(a, exam)
        locked = a.get(f"/admin/questions/{mcq}").json()
        check("single-fetch now reports in_use True", locked["in_use"], True)
        # The whole reason the guard was dead: the list endpoint never sets it.
        row = next(r for r in a.get("/admin/questions?limit=500").json()
                   if r["id"] == mcq)
        check("list endpoint still reports in_use False", row["in_use"], False)

        section("the same question now opens frozen — banner shown, Save disabled")
        open_editor(d, mcq)
        check("frozen banner is shown", FROZEN in d.page_source, True)
        time.sleep(0.3)
        locked_btns = save_buttons(d)
        check("there are Save buttons", len(locked_btns) > 0, True)
        check("every Save button is disabled",
              all(not b.is_enabled() for b in locked_btns), True)
        drv.shot(d, "question-editor-live-frozen")
    finally:
        d.quit()


if __name__ == "__main__":
    sys.exit(run(main))
