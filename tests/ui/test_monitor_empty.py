#!/usr/bin/env python3
"""The live monitor for an exam nobody is registered for says so.

Open the monitor before a single candidate has been registered and every
number is zero and the candidate table has no rows. On its own that reads like
a page that failed to load, not one with nothing to show. The monitor now says
plainly that no one is registered yet — on the roster, where the table would
be, and on the attention card — so an invigilator knows the page is working and
the room is simply empty.

No candidate and no second browser are needed: the whole point is the empty
case, so this only drives the invigilator's side.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")


def main():
    """A monitor with no candidates registered shows an honest empty state"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"]])
    fx.publish(a, exam)                       # live, but nobody registered

    check("the exam really has no candidates",
          a.get(f"/admin/exams/{exam}/monitor").json()["candidates"], [])

    d = drv.browser(1400, 950)
    try:
        section("the empty monitor explains itself")
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/exams/{exam}/monitor")
        drv.wait_text(d, "No candidates yet", timeout=25)
        body = d.find_element(By.TAG_NAME, "body").text

        check("the roster says nobody is registered",
              "No candidates yet" in body, True)
        check("it reassures the page is live, not broken",
              "appear here" in body, True)
        check("the attention card agrees",
              "No one is registered for this exam yet." in body, True)
        # The bare column headers would read as a broken load; they are gone.
        check("no empty candidate table is shown",
              len(d.find_elements(By.XPATH, "//th[normalize-space()='Candidate']")), 0)
        drv.shot(d, "admin-monitor-empty")
    finally:
        d.quit(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
