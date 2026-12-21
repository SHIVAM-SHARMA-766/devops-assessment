#!/usr/bin/env python3
"""Removing a candidate who is mid-exam says so before it happens.

Pulling a candidate's record deletes their attempt and every answer. For a
candidate who has already finished that is housekeeping; for one who is writing
right now it ends the exam under them — their next save or refresh 404s. The
same generic line hid that difference. The prompt now calls out the live case
explicitly, and still keeps the plainer wording for a registration with no live
attempt.
"""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin, Api
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")


def make_named_candidate(a: Api, exam: int, name: str):
    """Register + assign a candidate with a distinct name, signed in for exam."""
    email = f"{fx.unique('cand')}@example.com"
    r = a.post("/admin/candidates", params={
        "email": email, "full_name": name, "password": fx.CANDIDATE_PASSWORD})
    assert r.status_code == 201, r.text
    uid = r.json()["id"]
    fx.assign(a, exam, [uid])
    cand = Api()
    assert cand.login(email, fx.CANDIDATE_PASSWORD, fx.exam_code(a, exam)).status_code == 200
    return cand, uid, email


def remove_button_for(d, email: str):
    """The Remove button in the table row that shows this candidate's email."""
    row = d.find_element(
        By.XPATH, f"//tr[.//p[contains(text(), '{email}')]]")
    return row.find_element(By.XPATH, ".//button[normalize-space()='Remove']")


def main():
    """A live candidate's removal warns louder than a dormant one's"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"], ids["msq"], ids["short"]])
    fx.publish(a, exam)

    # One candidate sitting the exam right now, one registered but not started.
    live, live_uid, live_email = make_named_candidate(a, exam, "Writer Live")
    fx.start(live, exam)
    dormant, dorm_uid, dorm_email = make_named_candidate(a, exam, "Idle Dormant")

    ov = a.get(f"/admin/exams/{exam}/overview").json()
    statuses = {c["email"]: c["status"] for c in ov["candidates"]}
    check("live candidate is in progress", statuses.get(live_email), "in_progress")
    check("dormant candidate has not started", statuses.get(dorm_email), "not_started")

    d = drv.browser(1500, 980)
    try:
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/exams/{exam}")
        drv.click_text(d, "Candidates")           # the ExamBuilder tab
        drv.wait_text(d, live_email)
        drv.wait_text(d, dorm_email)

        section("removing the live candidate names the live attempt")
        remove_button_for(d, live_email).click()
        drv.wait(d, "[role=dialog]")
        drv.wait_text(d, "taking this exam right now")
        time.sleep(0.4)                            # past the open animation
        dialog = d.find_element(By.CSS_SELECTOR, "[role=dialog]").text.lower()
        drv.shot(d, "remove_candidate_live")
        check("says they are taking it right now", "taking this exam right now" in dialog)
        check("warns it ends the exam for them", "ends it for them" in dialog)
        check("reassures the account survives", "account survives" in dialog)
        drv.click_text(d, "Cancel")
        drv.wait_no_dialog(d)
        check("live candidate still listed after Cancel",
              len(d.find_elements(By.XPATH, f"//p[contains(text(), '{live_email}')]")), 1)

        section("removing the dormant candidate uses the plain wording")
        remove_button_for(d, dorm_email).click()
        drv.wait(d, "[role=dialog]")
        drv.wait_text(d, "registration will be deleted")
        time.sleep(0.4)
        dialog = d.find_element(By.CSS_SELECTOR, "[role=dialog]").text.lower()
        drv.shot(d, "remove_candidate_dormant")
        check("plain registration wording", "registration will be deleted" in dialog)
        check("does not claim they are mid-exam",
              "taking this exam right now" not in dialog)
        drv.click_text(d, "Cancel")
        drv.wait_no_dialog(d)

        section("confirming actually removes the record")
        remove_button_for(d, dorm_email).click()
        drv.wait(d, "[role=dialog]")
        drv.wait_text(d, "registration will be deleted")
        time.sleep(0.4)
        drv.click_text(d, "Remove record")
        drv.wait_no_dialog(d)
        time.sleep(0.6)
        check("dormant candidate gone from the table",
              len(d.find_elements(By.XPATH, f"//p[contains(text(), '{dorm_email}')]")), 0)
        remaining = {c["email"] for c in
                     a.get(f"/admin/exams/{exam}/overview").json()["candidates"]}
        check("dormant record deleted on the server", dorm_email not in remaining)
        check("live record untouched", live_email in remaining)
    finally:
        d.quit()


if __name__ == "__main__":
    sys.exit(run(main))
