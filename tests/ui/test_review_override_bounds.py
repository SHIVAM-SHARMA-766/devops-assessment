#!/usr/bin/env python3
"""A manual score override is held between zero and the question's maximum.

Grading is the one thing an assessment product cannot get wrong quietly. The
re-evaluate dialog lets an invigilator set a free-text answer's score by hand;
the field says "0 - max" but a typed "-5" would sail through to the server,
which (before this) only guarded the ceiling. The dialog now refuses an
out-of-range score in the page, before it is sent, and says why.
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

DIALOG = "//*[@role='dialog' or @role='alertdialog']"


def press_in(d, root_xpath, label, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for b in d.find_elements(By.XPATH, f"{root_xpath}//button"):
            try:
                if label.lower() in b.text.strip().lower():
                    d.execute_script("arguments[0].click()", b)
                    return True
            except Exception:                                   # noqa: BLE001
                pass
        time.sleep(0.3)
    return False


def until(fn, timeout=20, step=0.4):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if fn():
                return True
        except Exception:                                       # noqa: BLE001
            pass
        time.sleep(step)
    return False


def main():
    """The re-evaluate dialog refuses a score outside 0..max, before sending"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["short"]])
    cand, _, _ = fx.make_candidate(a, exam)
    fx.publish(a, exam)

    att = fx.start(cand, exam)
    cand.put(f"/candidate/attempts/{att}/answers/{ids['short']}",
             json={"payload": {"text": "git chekout -b"}})   # a typo -> needs review
    cand.post(f"/candidate/attempts/{att}/submit")

    d = drv.browser(1400, 950)
    try:
        section("the attempt page offers to re-evaluate the flagged answer")
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/attempts/{att}")
        drv.wait_text(d, "Needs your review", timeout=25)
        check("there is a Review button", press_in(d, "//main", "Review"), True)
        check("the re-evaluate dialog opens",
              until(lambda: any("Re-evaluate" in e.text for e in
                    d.find_elements(By.XPATH, DIALOG))), True)

        section("a negative score is refused in the page, before it is sent")
        box = d.find_element(By.XPATH, f"{DIALOG}//input[@type='number']")
        box.clear(); box.send_keys("-5")
        # A reason too, so it is the score and not the missing reason being caught.
        d.find_element(By.XPATH, f"{DIALOG}//textarea").send_keys("clearly correct")
        press_in(d, DIALOG, "Save override")
        check("it says the score must be in range",
              until(lambda: "between 0 and" in d.find_element(By.XPATH, DIALOG).text), True)
        check("the dialog is still open, nothing saved",
              any("Re-evaluate" in e.text for e in d.find_elements(By.XPATH, DIALOG)), True)

        section("a score above the maximum is refused the same way")
        box = d.find_element(By.XPATH, f"{DIALOG}//input[@type='number']")
        box.clear(); box.send_keys("999")
        press_in(d, DIALOG, "Save override")
        check("it is caught too",
              until(lambda: "between 0 and" in d.find_element(By.XPATH, DIALOG).text), True)
        drv.shot(d, "admin-review-score-bounds")

        section("an in-range score goes through")
        box = d.find_element(By.XPATH, f"{DIALOG}//input[@type='number']")
        box.clear(); box.send_keys("2")
        press_in(d, DIALOG, "Save override")
        check("the dialog closes on a valid save",
              until(lambda: not any("Re-evaluate" in e.text
                    for e in d.find_elements(By.XPATH, DIALOG)), timeout=15), True)
        check("and the override stuck",
              fx_final_short(a, att), 2.0)
    finally:
        d.quit(); cand.close(); a.close()


def fx_final_short(a, att):
    ans = a.get(f"/admin/attempts/{att}").json()["answers"]
    return next(x for x in ans if x["type"] == "short")["final_score"]


if __name__ == "__main__":
    sys.exit(run(main))
