#!/usr/bin/env python3
"""Removing a blueprint row that holds picks asks first.

A row's shortlist lives and dies with the row: the backend deletes those links
when the blueprint is saved without it. So an admin who hits the X on a row
showing "4 / 4 picked" and then reflexively saves loses four hand-chosen
questions off the exam, with nothing said. The X now asks first when the row
actually holds picks — and still goes quietly for an empty or brand-new row.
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

REMOVE = "button[aria-label='Remove row']"


def main():
    """A row with picks warns before removal; an empty one does not"""
    a = admin()
    ids = fx.make_questions(a)
    # A bare exam (no loose questions) so the linux mcq is free to be shortlisted
    # into a blueprint row rather than sitting on the exam directly.
    exam = a.post("/admin/exams", json={
        "title": fx.unique("Blueprint Exam"), "duration_minutes": 90,
        "passing_percent": 50.0}).json()["id"]
    r = a.put(f"/admin/exams/{exam}/rows", json={
        "rows": [{"tags": ["linux"], "type": "mcq", "level": "basic",
                  "pick_count": 1, "serve_count": 1, "marks": 2}],
        "freshness_exams": 0, "skip_retaker_seen": True})
    check("blueprint row created", r.status_code, 200)
    a.post(f"/admin/exams/{exam}/rows/autofill")
    picked = a.get(f"/admin/exams/{exam}/rows").json()["rows"][0]["picked"]
    check("the row holds one picked question", picked, 1)

    d = drv.browser(1500, 980)
    try:
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/exams/{exam}")
        drv.click_text(d, "Questions")          # the ExamBuilder tab
        drv.wait_text(d, "1 / 1")               # the picked indicator on the row

        section("a row with picks warns, and Cancel keeps it")
        removes = d.find_elements(By.CSS_SELECTOR, REMOVE)
        check("one blueprint row on screen", len(removes), 1)
        removes[0].click()
        drv.wait(d, "[role=dialog]")
        drv.wait_text(d, "come off the exam")   # body is in the DOM
        time.sleep(0.4)                          # ...and visible, past the open animation
        dialog = d.find_element(By.CSS_SELECTOR, "[role=dialog]").text.lower()
        drv.shot(d, "row_remove_guard")
        check("warns the shortlist comes off the exam", "come off the exam" in dialog)
        check("names how many questions", "1 question" in dialog)
        drv.click_text(d, "Cancel")
        drv.wait_no_dialog(d)
        check("the row is still there after Cancel",
              len(d.find_elements(By.CSS_SELECTOR, REMOVE)), 1)

        section("an empty row is removed without a prompt")
        drv.click_text(d, "Add theory row")
        # Wait until the new, empty row's X exists alongside the first.
        drv.wait(d, REMOVE)
        import time as _t
        for _ in range(40):
            if len(d.find_elements(By.CSS_SELECTOR, REMOVE)) == 2:
                break
            _t.sleep(0.25)
        before = d.find_elements(By.CSS_SELECTOR, REMOVE)
        check("a new empty row was added", len(before), 2)
        before[-1].click()                       # the new one has no picks
        time.sleep(0.6)
        check("no confirm dialog appeared",
              len(d.find_elements(By.CSS_SELECTOR, "[role=dialog]")), 0)
        check("the empty row is gone", len(d.find_elements(By.CSS_SELECTOR, REMOVE)), 1)
    finally:
        d.quit()


if __name__ == "__main__":
    sys.exit(run(main))
