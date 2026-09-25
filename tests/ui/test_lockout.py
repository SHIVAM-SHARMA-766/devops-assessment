#!/usr/bin/env python3
"""The blank-screen lockout. Only testable in a real browser."""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By


def hide_tab(d):
    """Fire the same events the browser fires on a real tab switch."""
    d.execute_script("""
        Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
        Object.defineProperty(document, 'visibilityState',
                              {configurable: true, get: () => 'hidden'});
        document.dispatchEvent(new Event('visibilitychange'));
    """)


def show_tab(d):
    d.execute_script("""
        Object.defineProperty(document, 'hidden', {configurable: true, get: () => false});
        Object.defineProperty(document, 'visibilityState',
                              {configurable: true, get: () => 'visible'});
        document.dispatchEvent(new Event('visibilitychange'));
    """)


def locked(d):
    return len(d.find_elements(By.CSS_SELECTOR, "[role=alertdialog]")) > 0


def trigger_and_return(d, timeout=8):
    """Leave the exam, wait for the overlay, then come back through the button.

    The leading sleep respects the client's de-duplication window: the app
    deliberately ignores a second event fired immediately after the last one.
    """
    time.sleep(1.2)
    hide_tab(d)
    deadline = time.time() + timeout
    while time.time() < deadline and not locked(d):
        time.sleep(0.3)
    if not locked(d):
        return False
    show_tab(d)
    d.find_element(By.XPATH, "//div[@role='alertdialog']//button").click()
    time.sleep(0.8)
    return True


def main():
    """Lockout overlay on tab switch and fullscreen exit"""
    a = admin()
    ids = fx.make_questions(a)
    # No shuffling: this suite needs question 1 to be the multiple choice so the
    # "answer survives" check has a radio to click. Shuffling made it pass or
    # fail on luck.
    exam_id = fx.make_exam(a, [ids["mcq"], ids["short"]],
                           require_fullscreen=False, violation_flag_at=3,
                           shuffle_questions=False)
    email = f"{fx.unique('lock')}@example.com"
    uid = a.post("/admin/candidates", params={
        "email": email, "full_name": "Lockout Candidate",
        "password": "CandPass12345"}).json()["id"]
    fx.assign(a, exam_id, [uid]); fx.publish(a, exam_id)

    d = drv.browser()
    try:
        # Signing in lands straight on the instructions for that exam.
        drv.login(d, email, "CandPass12345", fx.exam_code(a, exam_id))
        drv.wait_text(d, "How this exam works", timeout=25)
        d.find_element(By.XPATH,
            "//label[contains(., \"I've read the rules\")]//input").click()
        time.sleep(0.4)
        drv.click_text(d, "Start exam")
        drv.wait_text(d, "Question 1", timeout=30)
        time.sleep(1.5)

        section("the exam is readable before anything happens")
        check("no lockout on a clean start", locked(d), False)
        check("the question is visible", "Question 1" in d.page_source, True)

        section("switching tab blanks the exam")
        hide_tab(d)
        time.sleep(1.5)
        check("the lockout appears", locked(d), True)
        check("it offers a single way back",
              len(d.find_elements(By.XPATH, "//div[@role='alertdialog']//button")), 1)
        check("it says the exam is hidden, not broken",
              "The exam is hidden" in d.page_source, True)
        check("it names what happened",
              "switched to another tab" in d.page_source, True)
        check("it says the clock is still running",
              "clock is still running" in d.page_source.lower(), True)

        overlay = d.find_element(By.CSS_SELECTOR, "[role=alertdialog]")
        rect = d.execute_script(
            "const r = arguments[0].getBoundingClientRect();"
            "return [r.width, r.height, getComputedStyle(arguments[0]).position]", overlay)
        check("it covers the full viewport",
              rect[0] >= d.execute_script("return window.innerWidth") and
              rect[1] >= d.execute_script("return window.innerHeight"), True)
        check("it is fixed, so scrolling cannot reveal the paper", rect[2], "fixed")

        question_visible = d.execute_script("""
            const el = [...document.querySelectorAll('h2')]
                .find(e => e.textContent.includes('Current working directory'));
            if (!el) return false;
            const r = el.getBoundingClientRect();
            const top = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
            return top ? top.closest('[role=alertdialog]') === null : false;
        """)
        check("the question is not reachable behind the overlay", question_visible, False)
        drv.shot(d, "ui-lockout")

        section("returning")
        show_tab(d)
        time.sleep(0.5)
        check("the overlay stays until the button is pressed", locked(d), True)
        d.find_element(By.XPATH, "//div[@role='alertdialog']//button").click()
        time.sleep(1.0)
        check("pressing the button returns to the exam", locked(d), False)
        check("the paper is readable again", "Current working directory" in d.page_source, True)

        section("one switch is counted once")
        # A real alt-tab fires visibilitychange and blur together; counting both
        # would flag an honest candidate at half the configured threshold.
        count = a.get(f"/admin/exams/{exam_id}/monitor").json()
        row = next(c for c in count["candidates"] if c["email"] == email)
        check("a single tab switch counted once", row["violations"], 1)

        section("repeated switches flag the attempt")
        for _ in range(2):
            check("the lockout triggers again", trigger_and_return(d), True)
        time.sleep(1.5)
        row = next(c for c in a.get(f"/admin/exams/{exam_id}/monitor").json()["candidates"]
                   if c["email"] == email)
        check("each switch is recorded", row["violations"], 3)
        check("the attempt is flagged at the threshold", row["flagged"], True)

        section("the answer survives the interruption")
        radios = d.find_elements(By.CSS_SELECTOR, "input[type=radio]")
        check("there is an option to select", len(radios) > 0, True)
        if radios:
            d.execute_script("arguments[0].click()", radios[0])
            time.sleep(2)
        trigger_and_return(d)
        time.sleep(1)
        d.refresh()
        drv.wait_text(d, "Question", timeout=25)
        time.sleep(2)
        checked = d.execute_script(
            "return [...document.querySelectorAll('input[type=radio]')].some(r => r.checked)")
        check("the answer is still there after a reload", checked, True)
    finally:
        d.quit()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
