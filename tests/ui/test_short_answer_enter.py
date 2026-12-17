#!/usr/bin/env python3
"""Enter submits a short answer, but not while an IME is composing a word.

The short-answer box submits on Enter — a quick way to hand in a one-line
answer. But Enter is also the key that commits an IME composition: the keypress
that picks a candidate word when typing a non-Latin script. If the box treated
that Enter as "submit", it would hand in a half-typed answer and swallow the
keystroke that was meant to finish the word.

The two cases are driven the same way — a keydown dispatched on the input — so
the ONLY difference between them is `isComposing`. That makes the test
self-checking: the composing Enter leaving the answer unsubmitted could be the
guard working OR the dispatch never reaching React, but the plain Enter right
after DOES submit through the same path, which proves the dispatch lands and so
the first case really exercised the guard.
"""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By

# The green badge shown only when the answer was explicitly submitted; the
# plain autosave line reads "You can change it until you submit the exam."
SUBMITTED = "You can still change it."

ENTER = """
arguments[0].dispatchEvent(new KeyboardEvent('keydown',
  {key: 'Enter', isComposing: arguments[1], bubbles: true, cancelable: true}));
"""


def submitted(d):
    return SUBMITTED in d.find_element(By.TAG_NAME, "body").text


def main():
    """Enter hands in a short answer, except mid-IME-composition"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["short"]], require_fullscreen=False,
                        shuffle_questions=False)
    cand, _, email = fx.make_candidate(a, exam)
    fx.publish(a, exam)
    code = fx.exam_code(a, exam)

    d = drv.browser()
    try:
        section("reach the short-answer question")
        drv.login(d, email, fx.CANDIDATE_PASSWORD, code)
        drv.wait_text(d, "How this exam works", timeout=25)
        d.find_element(By.XPATH,
                       "//label[contains(., \"I've read the rules\")]//input").click()
        time.sleep(0.3)
        drv.click_text(d, "Start exam")
        drv.wait_text(d, "Question 1", timeout=30)

        box = d.find_element(By.XPATH, "//input[@placeholder='Type your answer']")
        box.click()
        box.send_keys("systemctl restart nginx")
        check("nothing is submitted just from typing", submitted(d), False)

        section("Enter during IME composition does not submit")
        d.execute_script(ENTER, box, True)          # isComposing = true
        time.sleep(0.6)
        check("the composing Enter leaves the answer unsubmitted", submitted(d), False)

        section("a plain Enter submits")
        d.execute_script(ENTER, box, False)         # isComposing = false
        ok = False
        for _ in range(20):
            if submitted(d):
                ok = True
                break
            time.sleep(0.3)
        check("the plain Enter hands the answer in", ok, True)
        drv.shot(d, "candidate-short-answer-enter")
    finally:
        d.quit(); cand.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
