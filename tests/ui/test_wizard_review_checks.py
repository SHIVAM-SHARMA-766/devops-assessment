#!/usr/bin/env python3
"""The exam wizard is honest about effort, result visibility, and a dead window.

Three small wizard fixes, each with its own section:

1. The paper-shape chip said the same sentence whether the expected effort fit
   the time or ran past it — only the colour changed. The over-time case now
   says so in words.
2. "Reveal correct answers" is only meaningful when results are shown. Turning
   results off used to leave reveal silently stored as true (disabled in the UI
   but still set). It now clears when results are switched off, so the stored
   flags never contradict the screen.
3. Publishing an exam whose closing time is already in the past produced an exam
   nobody could ever start (the server refuses every start outside the window),
   and the review checklist said nothing about it. It is now a blocking row.
"""
import os, sys, time
from datetime import datetime, timedelta, timezone
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")


def label_input(d, text):
    return d.find_element(
        By.XPATH, f"//label[contains(normalize-space(.), \"{text}\")]//input")


def label_for(d, text):
    return d.find_element(
        By.XPATH, f"//label[contains(normalize-space(.), \"{text}\")]")


def main():
    """Wizard warns on over-long effort, clears reveal, blocks a past window"""
    a = admin()
    ids = fx.make_questions(a)
    loose = [ids["mcq"], ids["msq"], ids["short"]]   # 1 + 2 + 2 = 5 min of effort

    # Exam 1: a one-minute exam holding five minutes of work.
    tight = fx.make_exam(a, loose, duration_minutes=1)

    # Exam 2: a sane exam whose window has already closed, registration open.
    past_start = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    past_end = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    dead = fx.make_exam(a, loose, duration_minutes=90,
                        starts_at=past_start, ends_at=past_end)
    a.post(f"/admin/exams/{dead}/registration", params={"open": "true"})

    d = drv.browser(1500, 980)
    try:
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)

        section("effort longer than the time allowed says so, not just in red")
        d.get(f"{drv.BASE}/admin/exams/{tight}/setup")
        drv.click_text(d, "Questions")
        drv.wait_text(d, "longer than the time allowed")
        drv.shot(d, "wizard_effort_overrun")
        check("over-time effort is spelled out",
              "longer than the time allowed" in d.page_source)

        section("turning results off clears 'reveal correct answers'")
        drv.click_text(d, "Rules")
        drv.wait_text(d, "Reveal correct answers")
        reveal = label_input(d, "Reveal correct answers")
        check("reveal starts off", reveal.is_selected(), False)
        check("reveal starts disabled", reveal.get_attribute("disabled") is not None, True)
        label_for(d, "Show the result to candidates").click()
        time.sleep(0.25)
        reveal = label_input(d, "Reveal correct answers")
        check("reveal is enabled once results are shown",
              reveal.get_attribute("disabled") is None, True)
        label_for(d, "Reveal correct answers").click()
        time.sleep(0.25)
        check("reveal can be turned on", label_input(d, "Reveal correct answers").is_selected(), True)
        label_for(d, "Show the result to candidates").click()   # results back off
        time.sleep(0.25)
        reveal = label_input(d, "Reveal correct answers")
        check("reveal clears when results are switched off", reveal.is_selected(), False)
        check("reveal is disabled again", reveal.get_attribute("disabled") is not None, True)

        section("a closing time already in the past blocks publish")
        d.get(f"{drv.BASE}/admin/exams/{dead}/setup")
        drv.click_text(d, "Review and publish")
        drv.wait_text(d, "closing time is already in the past")
        drv.shot(d, "wizard_dead_window")
        check("review flags the dead window",
              "closing time is already in the past" in d.page_source)
        publish = d.find_element(
            By.XPATH, "//button[normalize-space()='Publish exam']")
        check("publish is blocked while the window is dead", publish.is_enabled(), False)
        # The server would refuse the start too, so the block matches reality.
        r = a.post(f"/admin/exams/{dead}/status", params={"status_value": "live"})
        if r.status_code == 200:
            cand, uid, email = fx.make_candidate(a, dead)
            cand.post(f"/candidate/exams/{dead}/acknowledge")
            start = cand.post(f"/candidate/exams/{dead}/start")
            check("a candidate cannot start it even if forced live", start.status_code, 403)
    finally:
        d.quit()


if __name__ == "__main__":
    sys.exit(run(main))
