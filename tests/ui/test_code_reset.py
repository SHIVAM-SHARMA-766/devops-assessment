#!/usr/bin/env python3
"""Resetting code asks first, so a misclick does not wipe a solution.

The programming workspace has "Reset code" a few pixels from "Run examples". A
single click used to replace everything written with the starter, with no undo
— a slip mid-exam that cost a candidate their whole answer. Now it asks, and a
cancel leaves the work exactly where it was.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")
PASSWORD = "CandPass12345"
MARKER = "zzz_candidate_work_42"


def main():
    """Reset code asks first, and cancelling keeps the candidate's work"""
    a = admin()
    ids = fx.make_questions(a)
    exam_id = fx.make_exam(a, [ids["programming"]], duration_minutes=90,
                           require_fullscreen=False, shuffle_questions=False)
    email = f"{fx.unique('codereset')}@example.com"
    uid = a.post("/admin/candidates", params={
        "email": email, "full_name": "Code Reset", "password": PASSWORD}).json()["id"]
    fx.assign(a, exam_id, [uid])
    fx.publish(a, exam_id)

    d = drv.browser()
    try:
        section("the candidate writes some code")
        drv.login(d, email, PASSWORD, fx.exam_code(a, exam_id))
        drv.wait_text(d, "How this exam works", timeout=25)
        d.find_element(By.XPATH,
                       "//label[contains(., \"I've read the rules\")]//input").click()
        time.sleep(0.4)
        drv.click_text(d, "Start exam")
        drv.wait_text(d, "Question 1", timeout=30)
        drv.wait(d, ".cm-content", timeout=20)
        editor = d.find_element(By.CSS_SELECTOR, ".cm-content")
        editor.click()
        editor.send_keys(MARKER)
        time.sleep(0.5)
        check("the typed code is in the editor", MARKER in d.page_source, True)

        section("reset asks first, and cancel keeps the work")
        drv.click_text(d, "Reset code")
        drv.wait_text(d, "Reset your code?", timeout=10)
        check("a confirmation is shown, not an instant wipe",
              bool(d.find_elements(By.CSS_SELECTOR, "[role=dialog]")), True)
        d.find_element(By.XPATH, "//div[@role='dialog']//button[normalize-space()='Cancel']").click()
        time.sleep(0.6)
        check("cancelling leaves the code untouched", MARKER in d.page_source, True)

        section("confirming does reset it")
        drv.click_text(d, "Reset code")
        drv.wait_text(d, "Reset your code?", timeout=10)
        d.find_element(By.XPATH,
                       "//div[@role='dialog']//button[normalize-space()='Reset code']").click()
        gone = False
        for _ in range(10):
            if MARKER not in d.page_source:
                gone = True
                break
            time.sleep(0.5)
        check("confirming clears the work back to the starter", gone, True)
    finally:
        d.quit()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
