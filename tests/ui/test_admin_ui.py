#!/usr/bin/env python3
"""The admin console: guided question creation, and the scoped review queue."""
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


def dialog_button(d, text):
    return d.find_element(By.XPATH, f"//div[@role='dialog']//button[contains(., '{text}')]")


def main():
    """Admin console: question builder and review queue"""
    a = admin()
    # something for the queue to hold
    ids = fx.make_questions(a)
    exam_id = fx.make_exam(a, [ids["mcq"], ids["short"], ids["programming"]])
    cand, uid, email = fx.make_candidate(a, exam_id)
    fx.assign(a, exam_id, [uid]); fx.publish(a, exam_id)
    att = fx.start(cand, exam_id)
    cand.put(f"/candidate/attempts/{att}/answers/{ids['mcq']}",
             json={"payload": {"option_id": ids["mcq_options"]["ls"]}})
    cand.put(f"/candidate/attempts/{att}/answers/{ids['short']}",
             json={"payload": {"text": "git chekout -b"}})
    cand.post(f"/candidate/attempts/{att}/submit")

    d = drv.browser()
    try:
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        drv.wait_text(d, "Dashboard")

        section("admin shell")
        links = [e.text for e in d.find_elements(By.CSS_SELECTOR, "aside nav a")]
        check("navigation is a sidebar", len(links) >= 4, True)
        check("it covers the admin's work",
              {"Dashboard", "Exams", "Question bank", "Audit log"} <= set(links), True)
        check("there is no global candidate directory",
              any("Candidate" in l for l in links), False)
        check("the signed-in admin is shown", "Administrator" in d.page_source, True)
        drv.shot(d, "admin-dashboard")

        section("question bank")
        d.get(f"{drv.BASE}/admin/questions")
        drv.wait_text(d, "Question bank")
        drv.wait_rows(d, 1)
        check("the bank summarises each type",
              all(t in d.page_source for t in
                  ["Multiple choice", "Short answer", "Practical lab", "Programming"]), True)

        section("guided question creation")
        drv.click_text(d, "New question")
        drv.wait_text(d, "What kind of question?", timeout=15)
        check("it asks for the type first", "What kind of question" in d.page_source, True)
        check("every type is offered",
              len(d.find_elements(By.CSS_SELECTOR, "[role=dialog] button")) >= 5, True)
        check("each type explains itself",
              "One correct option" in d.page_source and
              "Code run against tests" in d.page_source, True)
        drv.shot(d, "admin-question-type")

        # --- a multiple choice question, made entirely through the UI ------
        dialog_button(d, "Multiple choice").click()
        drv.wait_text(d, "Basics", timeout=15)
        check("only the fields this type needs are shown",
              "Options" in d.page_source and "Test cases" not in d.page_source, True)
        check("the bank is organised by tags, not a fixed module list",
              "Tags" in d.page_source and "Module" not in d.page_source, True)

        code = fx.unique("ui-mcq")
        inputs = d.find_elements(By.CSS_SELECTOR, "[role=dialog] input.input")
        inputs[0].send_keys(code)                       # question code
        d.find_elements(By.CSS_SELECTOR, "[role=dialog] input.input")[1].send_keys(
            "Which command lists files?")               # title
        d.find_element(By.CSS_SELECTOR, "[role=dialog] textarea").send_keys(
            "Name the command that **lists** files in the current directory.")

        opts = [e for e in d.find_elements(By.CSS_SELECTOR, "[role=dialog] input.input")
                if e.get_attribute("placeholder") and
                e.get_attribute("placeholder").startswith("Option")]
        check("four option boxes are ready to fill", len(opts) >= 4, True)
        for box, text in zip(opts, ["ls", "pwd", "cd", "rm"]):
            box.send_keys(text)

        drv.click_text(d, "Preview")
        time.sleep(0.8)
        check("the author can preview the rendered question",
              "As the candidate sees it" in d.page_source, True)
        drv.shot(d, "admin-question-editor")

        dialog_button(d, "Create question").click()
        drv.wait_no_dialog(d)
        drv.wait_rows(d, 1)
        check("the question is created", code in d.page_source, True)

        section("validation guides rather than fails")
        drv.click_text(d, "New question")
        drv.wait_text(d, "What kind of question?", timeout=15)
        dialog_button(d, "Short answer").click()
        drv.wait_text(d, "Accepted answers", timeout=15)
        check("it lists what is still missing",
              "Before you can save" in d.page_source, True)
        check("saving is blocked until it is valid",
              dialog_button(d, "Create question").get_attribute("disabled") is not None, True)
        check("short answers are called out as the reviewed type",
              "only type sent for human review" in d.page_source, True)
        dialog_button(d, "Cancel").click()
        drv.wait_no_dialog(d)

        section("programming questions are language-neutral by default")
        drv.click_text(d, "New question")
        drv.wait_text(d, "What kind of question?", timeout=15)
        dialog_button(d, "Programming").click()
        drv.wait_text(d, "Code and tests", timeout=15)

        body = d.find_element(By.CSS_SELECTOR, "[role=dialog]").text
        for expected in ("Python", "JavaScript", "Java", "Bash"):
            check(f"{expected} can be allowed", expected in body, True)
        check("every language is on by default",
              "Every language, including any added" in body, True)
        check("the author is told why that is the default",
              "same question works in any of them" in body, True)
        check("visible and hidden tests are prepared",
              "Visible to candidate" in d.page_source, True)

        # Turning one off warns that it narrows who can answer.
        d.find_element(By.XPATH, "//div[@role='dialog']//button[contains(., 'Bash')]").click()
        time.sleep(0.5)
        check("removing a language warns about who is excluded",
              "cannot answer this question" in
              d.find_element(By.CSS_SELECTOR, "[role=dialog]").text, True)
        drv.shot(d, "admin-question-programming")
        dialog_button(d, "Cancel").click()
        drv.wait_no_dialog(d)

        section("review queue is scoped to free text")
        d.get(f"{drv.BASE}/admin/exams/{exam_id}/review")
        drv.wait_text(d, "Review queue", timeout=20)
        check("the queue holds the short answer", "git chekout -b" in d.page_source, True)
        check("it shows the accepted answers", "git switch -c" in d.page_source, True)
        check("the wrong multiple choice is not queued",
              "Current working directory" in d.page_source, False)
        check("the programming answer is not queued",
              "Second largest" in d.page_source, False)
        drv.shot(d, "admin-review-queue")

        check("identical answers are grouped into one decision",
              "identical answers grouped" in d.page_source, True)
        check("names are hidden while reviewing",
              email in d.page_source, False)

        section("bulk decision")
        # Accept marks the group up; nothing is written until Apply, and Apply
        # still demands a reason.
        d.find_element(By.XPATH, "//button[contains(., 'Accept')]").click()
        time.sleep(0.4)
        check("nothing is applied until it is applied",
              "Apply 1 decision" in d.page_source, True)
        drv.click_text(d, "Apply 1 decision")
        drv.wait_text(d, "Reason", timeout=15)
        check("a reason is demanded", "Reason" in d.page_source, True)
        d.find_element(By.CSS_SELECTOR, "[role=dialog] textarea").send_keys("Spelling slip.")
        dialog_button(d, "Apply").click()
        time.sleep(3)
        check("the queue empties after the decision",
              "Nothing to review" in d.page_source, True)
        drv.shot(d, "admin-review-empty")

        section("the attempt page separates review from the rest")
        d.get(f"{drv.BASE}/admin/attempts/{att}")
        drv.wait_text(d, "All answers", timeout=20)
        check("answers still all listed", "All answers" in d.page_source, True)
        check("the override is recorded", "Spelling slip" in d.page_source, True)
        drv.shot(d, "admin-attempt-review")
    finally:
        d.quit()
    a.close()
    cand.close()


if __name__ == "__main__":
    sys.exit(run(main))
