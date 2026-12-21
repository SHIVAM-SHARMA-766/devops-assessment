#!/usr/bin/env python3
"""The close confirmation tells the truth about candidates mid-exam.

Closing a live exam does not pull out a candidate who is already sitting — their
attempt runs on until they submit or time out (see test_close_in_progress). The
old dialog said "Nobody will be able to start or continue after closing", which
would make an invigilator think one click had cut everyone off. The dialog now
names how many are in progress and says they keep their attempt.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")


def main():
    """Close confirm names the in-progress candidates instead of claiming a hard stop"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"], ids["short"]])
    fx.publish(a, exam)
    a.post(f"/admin/exams/{exam}/registration", params={"open": True})
    # One candidate actually sitting, so the overview shows one in progress.
    sitting, _, _ = fx.make_candidate(a, exam)
    fx.start(sitting, exam)

    d = drv.browser(1300, 950)
    try:
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/exams/{exam}")
        drv.click_text(d, "Close exam")        # the header action, opens the confirm
        drv.wait(d, "[role=dialog]")
        drv.wait_text(d, "keep their attempt")
        drv.shot(d, "close_confirm")

        body = d.find_element(drv.By.CSS_SELECTOR, "[role=dialog]").text.lower()
        section("the confirmation is honest about who is affected")
        check("names the one candidate in progress", "1 candidate" in body)
        check("says their attempt keeps going", "keep their attempt" in body)
        check("spells out that closing does not end it for them",
              "does not end it" in body)
        check("drops the old false 'continue after closing' claim",
              "continue after closing" not in body)
        check("still explains new starts are blocked", "start" in body)
    finally:
        d.quit()


if __name__ == "__main__":
    sys.exit(run(main))
