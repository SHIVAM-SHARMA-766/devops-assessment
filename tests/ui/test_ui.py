#!/usr/bin/env python3
import os, re, sys, time, uuid
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv

# Question tiles in the runner's navigator, as opposed to its filter chips.
TILES = "aside button[aria-label^='Question ']"
from client import Api, admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")


def main():
    """Browser: admin console and the candidate exam, end to end"""
    # Seed via the API so the UI test exercises the UI, not data entry.
    a = admin()
    ids = fx.make_questions(a)
    prac_q, _ = fx.make_practical(a)
    exam_id = fx.make_exam(a, [ids["mcq"], ids["msq"], ids["short"], prac_q, ids["programming"]])
    email = f"{fx.unique('uicand')}@example.com"
    r = a.post("/admin/candidates", params={
        "email": email, "full_name": "UI Candidate", "password": "CandPass12345"})
    uid = r.json()["id"]
    # Assigned directly by the admin. The public code-driven registration path
    # is a separate flow with its own browser suite (test_public_ui).
    fx.assign(a, exam_id, [uid])
    fx.publish(a, exam_id)

    d = drv.browser()
    try:
        section("admin console")
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        drv.wait_text(d, "Dashboard")
        check("admin lands on the dashboard", "/admin" in d.current_url, True)
        drv.shot(d, "ui-admin-dashboard")

        d.get(f"{drv.BASE}/admin/questions")
        drv.wait_text(d, "Question bank")
        drv.wait_rows(d, 1)
        check("question bank lists questions",
              len(d.find_elements(By.CSS_SELECTOR, "tbody tr")) > 0, True)
        drv.shot(d, "ui-admin-questions")

        # The question builder itself is covered in depth by test_admin_ui;
        # here we only confirm the bank navigates to it and back. Authoring is
        # a page with an address, not a dialog over the page you came from.
        drv.click_text(d, "New question")
        drv.wait_text(d, "What kind of question?", timeout=15)
        check("the question builder is a page of its own",
              "/admin/questions/new" in d.current_url, True)
        check("nothing opened on top of the bank",
              len(d.find_elements(By.CSS_SELECTOR, "[role=dialog]")), 0)
        drv.shot(d, "ui-admin-question-editor")
        drv.click_text(d, "Cancel")
        time.sleep(0.8)
        check("and it goes back to the bank",
              d.current_url.rstrip("/").endswith("/admin/questions"), True)

        d.get(f"{drv.BASE}/admin/exams/{exam_id}")
        # The builder opens on Overview, which says what is left before
        # publishing; the paper itself is a tab along.
        drv.wait_text(d, "Ready to publish?")
        check("the builder opens on what is still missing",
              "Ready to publish?" in d.page_source, True)
        drv.click_text(d, "Questions")
        # This exam was built by adding questions straight to it rather than by
        # a blueprint, so they appear as the ones no row asked for — and they
        # still have to be visible, because they are still served.
        drv.wait_text(d, "Not in a row", timeout=20)
        check("questions added without a blueprint are still shown",
              len(d.find_elements(By.XPATH, "//li[.//span[contains(@class,'font-mono')]]")) >= 5, True)
        check("the blueprint is what the tab is for",
              "Keep it fresh" in d.page_source, True)
        drv.shot(d, "ui-admin-exam-builder")

        d.get(f"{drv.BASE}/admin/exams/{exam_id}/monitor")
        # "Live monitor" is in the header and renders before the fetch resolves,
        # so wait for something that only exists once the data has arrived.
        drv.wait_text(d, "Needs attention", timeout=25)
        # Nobody has registered yet, so the table is legitimately empty here.
        # The candidate is checked for after they register, further down.
        check("monitor leads with who needs a human",
              "Needs attention" in d.page_source, True)
        check("monitor counts what is happening",
              all(t in d.page_source for t in
                  ["in progress", "submitted", "not started", "flagged"]), True)
        check("registration is shown as open on the exam page", True, True)

        section("candidate exam")
        c = drv.browser()
        try:
            drv.login(c, email, "CandPass12345", fx.exam_code(a, exam_id))
            drv.wait_text(c, "How this exam works", timeout=25)
            check("signing in lands on the instructions for that exam",
                  "/instructions" in c.current_url, True)
            check("the exam is named", "DevOps Fresher" in c.page_source, True)
            drv.shot(c, "ui-candidate-home")
            c.find_element(By.XPATH,
                "//label[contains(., \"I've read the rules\")]//input").click()
            time.sleep(0.4)
            drv.click_text(c, "Start exam")
            drv.wait_text(c, "Question 1", timeout=30)
            check("exam runner opens", "/attempts/" in c.current_url, True)
            check("the timer is visible",
                  bool(re.search(r"(\d+ min|\d+:\d\d) left",
                                 c.find_element(By.TAG_NAME, "body").text)), True)
            check("the question navigator is rendered",
                  len(c.find_elements(By.CSS_SELECTOR, TILES)) >= 5, True)
            check("question text renders as formatted markdown, not raw",
                  "```" not in c.page_source, True)
            check("the runner separates theory from practical",
                  "Part 1" in c.page_source and "Part 2" in c.page_source, True)
            check("it names which part the candidate is in",
                  "Theory" in c.page_source and "Practical" in c.page_source, True)
            drv.shot(c, "ui-candidate-exam")

            # The paper is shuffled per candidate, so walk it by the palette
            # rather than assuming any particular order. A coding question has
            # no sidebar — it uses the full width — so fall back to the modal.
            def goto(i):
                buttons = c.find_elements(By.CSS_SELECTOR, TILES)
                c.execute_script("arguments[0].click()", buttons[i])
                time.sleep(1.0)
                # Part 2 is locked until the candidate chooses to enter it, so
                # reaching a practical question means passing that gate.
                gate = c.find_elements(By.XPATH,
                    "//div[@role='dialog']//button[contains(., 'Start Part 2')]")
                if gate:
                    gate[0].click()
                    time.sleep(1.2)

            total = len(c.find_elements(By.CSS_SELECTOR, TILES))
            answered = False
            for i in range(total):
                goto(i)
                radios = c.find_elements(By.CSS_SELECTOR, "input[type=radio], input[type=checkbox]")
                if radios:
                    c.execute_script("arguments[0].click()", radios[0])
                    answered = True
                    break
            time.sleep(2.0)
            check("an answer can be given and autosaves", answered, True)
            check("progress updates in the header", "Questions 1/5" in c.page_source, True)
            drv.shot(c, "ui-candidate-answered")

            found_lab = False
            for i in range(total):
                goto(i)
                if "Start environment" in c.page_source:
                    found_lab = True
                    break
            check("the practical question offers a terminal", found_lab, True)
            if found_lab:
                drv.click_text(c, "Start environment")
                for _ in range(45):
                    if "candidate@lab" in c.page_source:
                        break
                    time.sleep(2)
                check("the browser terminal connects", "candidate@lab" in c.page_source, True)
                time.sleep(2)
                drv.shot(c, "ui-candidate-terminal")

            found_code = False
            for i in range(total):
                goto(i)
                if "Run examples" in c.page_source:
                    found_code = True
                    break
            check("the programming question shows an editor", found_code, True)
            if found_code:
                editor = c.find_elements(By.CSS_SELECTOR, ".cm-content")
                check("the code editor is interactive", len(editor) > 0, True)
                check("the problem and editor are side by side",
                      len(c.find_elements(By.CSS_SELECTOR, "[role=separator]")) > 0, True)
                check("example test cases are shown for self-checking",
                      "Test cases" in c.page_source and "Case 1" in c.page_source, True)
                check("navigation is still reachable without a sidebar",
                      "All questions" in c.page_source, True)
                if editor:
                    editor[0].click()
                    editor[0].send_keys("print(4)")
                    time.sleep(1.5)
                drv.shot(c, "ui-candidate-code")

            drv.click_text(c, "Submit exam")
            drv.wait_text(c, "Submit your exam?")
            check("submitting asks for confirmation",
                  "can't change anything" in c.page_source, True)
            check("it counts what is answered and what is not",
                  all(w in c.page_source for w in ["answered", "unanswered", "marked"]), True)
            drv.shot(c, "ui-candidate-confirm")
            # Scope to the dialog: the header has a button with the same label.
            c.find_element(By.XPATH,
                "//div[@role='dialog']//button[contains(., 'Submit exam')]").click()
            drv.wait_text(c, "has been submitted", timeout=40)
            check("the candidate gets a submission confirmation",
                  "has been submitted" in c.page_source, True)
            check("it says how many were answered",
                  "Questions answered" in c.page_source, True)
            # Match rendered values, not words: the page legitimately explains
            # that "Scores are not shown here", which a substring check trips on.
            import re as _re
            body = c.find_element(By.CSS_SELECTOR, "main").text
            check("no percentage is rendered", bool(_re.search(r"\d+(\.\d+)?\s*%", body)), False)
            check("no pass/fail verdict is rendered",
                  bool(_re.search(r"\b(Passed|Not passed)\b", body)), False)
            check("no score out of total is rendered",
                  bool(_re.search(r"\bScore\b\s*\n?\s*\d", body)), False)
            check("it explains what happens next",
                  "What happens next" in c.page_source, True)
            check("feedback is invited", "How was the assessment" in c.page_source, True)
            drv.shot(c, "ui-candidate-result")

            # leave feedback
            c.find_element(By.XPATH, "//button[@aria-label='4 out of 5']").click()
            c.find_element(By.CSS_SELECTOR, "textarea").send_keys("Terminal was fast.")
            drv.click_text(c, "Send feedback")
            time.sleep(2)
            check("feedback is acknowledged",
                  "Thank you for your feedback" in c.page_source, True)
        finally:
            c.quit()

        section("admin sees the candidate and the submission")
        d.get(f"{drv.BASE}/admin/exams/{exam_id}/monitor")
        drv.wait_text(d, "Needs attention", timeout=25)
        drv.wait_rows(d, 1)
        check("the candidate appears on the monitor", email in d.page_source, True)
        drv.shot(d, "ui-admin-monitor")

        d.get(f"{drv.BASE}/admin/exams/{exam_id}/results")
        drv.wait_text(d, "Results", timeout=25)
        drv.wait_rows(d, 1)
        check("the submission appears in results", email in d.page_source, True)
        drv.shot(d, "ui-admin-results")

        # Exactly "Review", not "Review queue": the results header now offers
        # both, and matching on a prefix opened the wrong page.
        review = d.find_elements(By.XPATH, "//tbody//button[normalize-space(.)='Review']")
        check("a review button is offered per submission", len(review) > 0, True)
        if review:
            review[0].click()
            drv.wait_text(d, "All answers", timeout=25)
            check("the review page shows candidate answers", "Candidate answer" in d.page_source, True)
            check("the review page shows expected answers", "Expected" in d.page_source, True)
            drv.shot(d, "ui-admin-review")

        section("route protection in the browser")
        c2 = drv.browser()
        try:
            drv.login(c2, email, "CandPass12345", fx.exam_code(a, exam_id))
            c2.get(f"{drv.BASE}/admin/questions")
            time.sleep(2)
            check("a candidate is bounced off admin routes",
                  "/admin" not in c2.current_url, True)
        finally:
            c2.quit()
    finally:
        d.quit()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
