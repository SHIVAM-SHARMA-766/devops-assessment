#!/usr/bin/env python3
"""Publishing from the wizard saves what the author just reviewed.

The review step reads the values held in the wizard's form, but the step rail
down the side jumps between steps without saving — only a Next button saves. So
an edit made on Basics and then reviewed on the last step may never have reached
the server. Before the fix, Publish posted the live status without flushing that
edit: the exam went live with its older stored values while the review screen
showed (and the author signed off on) the newer ones.

This drives the real browser down exactly that path — edit a Basics field, reach
Review through the rail (not Next), publish — then asks the server what it stored.
"""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")


def main():
    """Wizard publish flushes an unsaved Basics edit"""
    a = admin()
    ids = fx.make_questions(a)
    # A long clock so the wizard's "effort fits the exam" check never blocks the
    # Publish button, and a passing score we will change to something unmistakable.
    exam = fx.make_exam(a, [ids["mcq"], ids["msq"], ids["short"]],
                        duration_minutes=180, passing_percent=50.0)

    before = a.get(f"/admin/exams/{exam}").json()
    section("starting point")
    check("exam is a draft", before["status"], "draft")
    check("passing score is 50 on the server", before["passing_percent"], 50.0)

    d = drv.browser(1300, 950)
    try:
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/exams/{exam}/setup")
        drv.wait(d, "input[type=number]")

        section("edit Basics, then reach Review through the step rail (no Next)")
        # Passing score is the second number field on Basics (duration, passing,
        # attempts). Change it without clicking Next, so nothing is saved yet.
        drv.fill(d, "input[type=number]", "77", index=1)
        time.sleep(0.3)

        # Jump to the last step via the rail — the path that skips the save.
        drv.click_text(d, "Review and publish")
        drv.wait_text(d, "Publish exam")
        check("still a draft on the server before publishing",
              a.get(f"/admin/exams/{exam}").json()["status"], "draft")

        section("publish, then read back what the server stored")
        drv.click_text(d, "Publish exam")
        # Publish flushes the edit, goes live, and routes off the setup page.
        for _ in range(40):
            if "/setup" not in d.current_url:
                break
            time.sleep(0.5)
        drv.shot(d, "wizard_publish_flush")

        after = a.get(f"/admin/exams/{exam}").json()
        check("exam is now live", after["status"], "live")
        check("the edited passing score reached the server",
              after["passing_percent"], 77.0)
    finally:
        d.quit()


if __name__ == "__main__":
    sys.exit(run(main))
