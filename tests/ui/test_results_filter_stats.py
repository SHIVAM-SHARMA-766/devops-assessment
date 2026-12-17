#!/usr/bin/env python3
"""The results summary describes the exam; the filters only narrow the table.

The outcome/flag filters used to be sent to the server, so the page only ever
had the filtered rows — and it computed its summary cards from them. Filter to
"Passed only" and the overview read "Not passed: 0" with an average of just the
passers, calling that the exam average. The filters now narrow the table in the
browser while the cards keep describing the whole exam.
"""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")


def stat(d, label):
    """The value shown on the summary card with this label."""
    card = d.find_element(
        By.XPATH, f"//div[contains(@class,'card')][.//p[normalize-space()='{label}']]")
    return card.find_element(By.XPATH, ".//p[contains(@class,'text-2xl')]").text.strip()


def rows(d):
    return d.find_elements(By.CSS_SELECTOR, "tbody tr")


def submit(cand, exam, qid, option_id):
    att = fx.start(cand, exam)
    cand.put(f"/candidate/attempts/{att}/answers/{qid}",
             json={"payload": {"option_id": option_id}})
    cand.post(f"/candidate/attempts/{att}/submit")


def main():
    """The summary cards stay exam-wide while the outcome filter narrows the table"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"]], passing_percent=50.0)
    right, wrong = ids["mcq_options"]["pwd"], ids["mcq_options"]["ls"]

    p1, _, _ = fx.make_candidate(a, exam)
    p2, _, _ = fx.make_candidate(a, exam)
    f1, _, _ = fx.make_candidate(a, exam)
    fx.publish(a, exam)
    submit(p1, exam, ids["mcq"], right)   # pass
    submit(p2, exam, ids["mcq"], right)   # pass
    submit(f1, exam, ids["mcq"], wrong)   # fail

    d = drv.browser(1400, 950)
    try:
        section("the cards describe the whole exam")
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/exams/{exam}/results")
        drv.wait_text(d, "Submissions", timeout=25)
        time.sleep(0.6)
        check("three submissions", stat(d, "Submissions"), "3")
        check("two passed", stat(d, "Passed"), "2")
        check("one did not", stat(d, "Not passed"), "1")
        check("the table shows all three", len(rows(d)), 3)

        section("filtering to passed narrows the table but not the cards")
        Select(d.find_elements(By.CSS_SELECTOR, "select.input")[0]).select_by_visible_text("Passed only")
        time.sleep(0.6)
        check("the table now shows only the two passers", len(rows(d)), 2)
        check("but submissions still reads the whole exam", stat(d, "Submissions"), "3")
        check("and 'not passed' is still one, not zero", stat(d, "Not passed"), "1")

        section("a filter that matches nobody says so, cards unchanged")
        Select(d.find_elements(By.CSS_SELECTOR, "select.input")[0]).select_by_visible_text("All outcomes")
        Select(d.find_elements(By.CSS_SELECTOR, "select.input")[1]).select_by_visible_text("Flagged only")
        time.sleep(0.6)
        check("the table says nothing matches",
              "Nothing matches this filter" in d.find_element(By.TAG_NAME, "main").text, True)
        check("the cards still describe the exam", stat(d, "Submissions"), "3")
        drv.shot(d, "admin-results-filter-stats")
    finally:
        d.quit(); p1.close(); p2.close(); f1.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
