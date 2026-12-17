#!/usr/bin/env python3
"""A dialog taller than it can show says there is more below, and stops once read.

The shared Modal caps its body height and scrolls what does not fit. With the
footer pinned under it, a body that overflowed simply stopped at a hard edge
and read as complete — a candidate on a short screen could miss half the
question list. The body now carries a fade (and a down chevron) at an edge the
content runs past: a "down" hint while there is more below, flipping to an "up"
hint once scrolled to the end.

Driven through the candidate's "Jump to question" navigator, which stacks a
tile per question. Forty questions in a short window guarantee the overflow, so
the hint is exercised against real rendered content, not a contrived height.
"""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By

DIALOG = "[role=dialog]"
BODY = "[role=dialog] .overflow-y-auto"


def hint(d, where):
    return bool(d.find_elements(By.CSS_SELECTOR, f"[role=dialog] [data-scroll-shadow='{where}']"))


def mint_mcqs(a, n):
    tag = fx.unique("scroll")
    ids = []
    for i in range(n):
        r = a.post("/admin/questions", json={
            "code": f"{tag}-{i}", "type": "mcq", "difficulty": "basic",
            "title": f"Question {i}", "body_md": f"Pick the right one for {i}.",
            "marks": 1, "tags": ["scroll"],
            "options": [{"text": "a", "is_correct": i % 2 == 0},
                        {"text": "b", "is_correct": i % 2 == 1}],
        })
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    return ids


def main():
    """The modal shows a scroll hint that tracks where the body is"""
    a = admin()
    exam = fx.make_exam(a, mint_mcqs(a, 40), require_fullscreen=False,
                        shuffle_questions=False)
    cand, _, email = fx.make_candidate(a, exam)
    fx.publish(a, exam)
    code = fx.exam_code(a, exam)

    # Narrow enough that the top-bar "Questions" button (xl:hidden) shows, short
    # enough that forty tiles overflow the body's max height.
    d = drv.browser(1100, 520)
    try:
        section("open a navigator taller than the dialog can show")
        drv.login(d, email, fx.CANDIDATE_PASSWORD, code)
        drv.wait_text(d, "How this exam works", timeout=25)
        d.find_element(By.XPATH,
                       "//label[contains(., \"I've read the rules\")]//input").click()
        time.sleep(0.3)
        drv.click_text(d, "Start exam")
        drv.wait_text(d, "Question 1", timeout=30)
        d.find_element(By.XPATH,
                       "//button[contains(., 'Questions') and contains(., '/')]").click()
        drv.wait_text(d, "Jump to question", timeout=20)
        time.sleep(0.6)                       # let the measure settle

        body = d.find_element(By.CSS_SELECTOR, BODY)
        check("the body really does overflow",
              d.execute_script("return arguments[0].scrollHeight > arguments[0].clientHeight + 1;", body),
              True)
        check("it hints there is more below", hint(d, "down"), True)
        check("and not that there is more above, at the top", hint(d, "up"), False)

        section("scroll to the end and the hint flips")
        d.execute_script("arguments[0].scrollTop = arguments[0].scrollHeight;", body)
        time.sleep(0.6)
        check("the 'more below' hint is gone once read to the end", hint(d, "down"), False)
        check("and now it hints there is more above", hint(d, "up"), True)
        drv.shot(d, "candidate-modal-scroll-hint")
    finally:
        d.quit(); cand.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
