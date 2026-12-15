#!/usr/bin/env python3
"""The buzzer, in a real browser.

When the clock runs out, the candidate must be taken off the paper — not left
sitting on a frozen 0:00 that still takes keystrokes the server has already
stopped accepting. The server expires the attempt by itself (test_timer proves
that); this proves the browser acts on it: the runner gives way to the result,
the candidate cannot still be answering, and the work done before the buzzer
was graded.

It costs about a minute, because a minute is the shortest exam the API will
build and there is no honest way to fake the passage of time to the server.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import re

import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")


def main():
    """When time runs out the browser hands the paper in on its own"""
    a = admin()
    ids = fx.make_questions(a)
    # The shortest exam the API will make, with nothing in the way of watching
    # the clock: no full screen to grant, no shuffle, no proctoring.
    exam_id = fx.make_exam(a, [ids["mcq"]], duration_minutes=1,
                           require_fullscreen=False, shuffle_questions=False,
                           shuffle_options=False)
    email = f"{fx.unique('timeup')}@example.com"
    uid = a.post("/admin/candidates", params={
        "email": email, "full_name": "Timeup Candidate",
        "password": "CandPass12345"}).json()["id"]
    fx.assign(a, exam_id, [uid])
    fx.publish(a, exam_id)

    c = drv.browser()
    try:
        section("the candidate starts the exam")
        drv.login(c, email, "CandPass12345", fx.exam_code(a, exam_id))
        drv.wait_text(c, "How this exam works", timeout=25)
        c.find_element(By.XPATH,
                       "//label[contains(., \"I've read the rules\")]//input").click()
        time.sleep(0.4)
        drv.click_text(c, "Start exam")
        drv.wait_text(c, "Question 1", timeout=30)
        check("the exam runner opens", "/attempts/" in c.current_url, True)

        # Answer it, so there is work to be graded when the buzzer goes.
        c.find_element(By.XPATH, "//label[contains(normalize-space(.), 'pwd')]").click()
        time.sleep(1.0)

        section("the clock runs out and the paper is handed in on its own")
        print("    (waiting up to ~90s for the one-minute clock to run out)")
        moved = False
        saw_cover = False
        for _ in range(90):
            if "Time's up" in c.page_source:
                saw_cover = True
            if "/result" in c.current_url:
                moved = True
                break
            time.sleep(1)
        check("the candidate is taken off the paper", moved, True)
        check("and not left sitting in the runner",
              "/attempts/" in c.current_url and "/result" not in c.current_url, False)
        # Opportunistic: the cover is brief (it gives way the moment the server
        # answers), so this is noted, not required.
        if saw_cover:
            check("the 'Time's up' cover was shown while handing in", saw_cover, True)

        section("the attempt expired and the answer still counted")
        m = re.search(r"/attempts/(\d+)/result", c.current_url)
        check("the result page carries the attempt id", bool(m), True)
        att_id = int(m.group(1))
        # Give the worker a moment to finish grading the expired attempt.
        state = ""
        for _ in range(12):
            state = a.get(f"/admin/attempts/{att_id}").json()["attempt"]["status"]
            if state == "expired":
                break
            time.sleep(2)
        check("the server recorded the attempt as expired", state, "expired")
        att = a.get(f"/admin/attempts/{att_id}").json()["attempt"]
        check("the answer given before the buzzer was graded", att["final_score"], 2.0)
    finally:
        c.quit()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
