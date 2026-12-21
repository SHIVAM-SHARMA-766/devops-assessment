#!/usr/bin/env python3
"""Deleting an exam someone is sitting is blocked up front, not on submit.

The API refuses to delete an exam while any attempt is in progress (the
candidate would lose their work mid-answer). The delete dialog already had that
count in its impact payload but never used it — it showed the type-the-code box,
let the admin type the code, and only surfaced the refusal on the 409 after they
clicked Delete. Now the dialog says who is sitting it instead of the code box and
keeps Delete disabled; once they have all finished, the code box returns and the
delete goes through.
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

TRASH = "button[aria-label='Delete exam']"
CODE_INPUT = "[role=dialog] input.font-mono"


def delete_button(d):
    return d.find_element(
        By.XPATH, "//div[@role='dialog']//button[normalize-space()='Delete exam']")


def main():
    """A live sitter blocks the delete; finishing it lets the delete through"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"], ids["msq"], ids["short"]])
    fx.publish(a, exam)
    code = fx.exam_code(a, exam)
    cand, uid, email = fx.make_candidate(a, exam)
    aid = fx.start(cand, exam)

    imp = a.get(f"/admin/exams/{exam}/deletion-impact").json()
    check("impact reports one in-progress sitter", imp["in_progress"], 1)

    d = drv.browser(1500, 980)
    try:
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/exams/{exam}")
        drv.wait(d, TRASH)

        section("while a candidate is sitting it, delete is blocked up front")
        d.find_element(By.CSS_SELECTOR, TRASH).click()
        drv.wait(d, "[role=dialog]")
        drv.wait_text(d, "sitting this exam right now")
        time.sleep(0.4)
        dialog = d.find_element(By.CSS_SELECTOR, "[role=dialog]").text.lower()
        drv.shot(d, "delete_exam_blocked")
        check("names that a candidate is sitting it", "sitting this exam right now" in dialog)
        check("points to close-and-wait", "close the exam and wait" in dialog)
        check("no type-the-code box while blocked",
              len(d.find_elements(By.CSS_SELECTOR, CODE_INPUT)), 0)
        check("Delete is disabled while blocked", delete_button(d).is_enabled(), False)
        drv.click_text(d, "Cancel")
        drv.wait_no_dialog(d)
        check("exam still exists after the blocked attempt",
              a.get(f"/admin/exams/{exam}").status_code, 200)

        section("once the candidate has finished, the code box returns")
        cand.post(f"/candidate/attempts/{aid}/submit")
        d.find_element(By.CSS_SELECTOR, TRASH).click()   # reopen → refetch impact
        drv.wait(d, "[role=dialog]")
        drv.wait(d, CODE_INPUT)                           # type-code box is back
        check("no 'sitting right now' block once finished",
              "sitting this exam right now" not in
              d.find_element(By.CSS_SELECTOR, "[role=dialog]").text.lower())
        check("Delete disabled until the code is typed", delete_button(d).is_enabled(), False)

        section("typing the code then deletes the exam")
        box = d.find_element(By.CSS_SELECTOR, CODE_INPUT)
        box.clear(); box.send_keys(code)
        time.sleep(0.2)
        check("Delete enabled once the code matches", delete_button(d).is_enabled(), True)
        delete_button(d).click()
        # The list reloads after a delete; the exam is gone from the server.
        for _ in range(40):
            if a.get(f"/admin/exams/{exam}").status_code == 404:
                break
            time.sleep(0.25)
        check("exam deleted from the server", a.get(f"/admin/exams/{exam}").status_code, 404)
    finally:
        d.quit()


if __name__ == "__main__":
    sys.exit(run(main))
