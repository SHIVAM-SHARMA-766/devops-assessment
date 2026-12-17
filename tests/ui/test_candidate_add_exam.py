#!/usr/bin/env python3
"""From the dashboard, a candidate adds a second exam with its code and a password.

The "Have another exam code?" card on a candidate's dashboard used to post to
endpoints that did not exist, so a candidate holding a second code could not add
it — the button only ever produced an error. This drives the real card: a
candidate already registered for one exam enters a second exam's code and a
password for it, and the second exam joins their list.
"""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By


def field(d, label):
    return d.find_element(By.CSS_SELECTOR, f"input[aria-label='{label}']")


def main():
    """The dashboard's add-by-code card enrols the candidate in a second exam"""
    a = admin()
    ids = fx.make_questions(a)
    exam_a = fx.make_exam(a, [ids["mcq"]])
    exam_b = fx.make_exam(a, [ids["mcq"]])
    cand, _, email = fx.make_candidate(a, exam_a)
    fx.publish(a, exam_b)
    a.post(f"/admin/exams/{exam_b}/registration?open=true")
    code_b = fx.exam_code(a, exam_b)
    title_b = a.get(f"/admin/exams/{exam_b}").json()["title"]
    code_a = fx.exam_code(a, exam_a)

    d = drv.browser(1300, 950)
    try:
        section("the candidate opens their dashboard")
        drv.login(d, email, fx.CANDIDATE_PASSWORD, code_a)
        d.get(f"{drv.BASE}/exams")
        drv.wait_text(d, "Have another exam code?", timeout=25)
        check("the second exam is not on the list yet", title_b in d.find_element(By.TAG_NAME, "body").text, False)

        section("they add the second exam by its code")
        field(d, "Exam code").send_keys(code_b)
        field(d, "Password for this exam").send_keys("SecondExam123")
        field(d, "Confirm password").send_keys("SecondExam123")
        drv.click_text(d, "Add exam")

        ok = False
        for _ in range(20):
            if title_b in d.find_element(By.TAG_NAME, "body").text:
                ok = True
                break
            time.sleep(0.5)
        check("the second exam now appears on their dashboard", ok, True)
        # And the server really enrolled them, not just the screen.
        listed = {e["id"] for e in cand.get("/candidate/exams").json()}
        check("the server has both registrations", {exam_a, exam_b} <= listed, True)
        drv.shot(d, "candidate-add-exam")
    finally:
        d.quit(); cand.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
