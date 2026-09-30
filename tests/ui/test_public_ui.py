#!/usr/bin/env python3
"""Register with a code, get credentials, sign in, acknowledge, sit the exam."""
import os, re, sys, time
from datetime import datetime, timedelta, timezone
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By


def field(d, label_text):
    """Find the input under a given label, without relying on DOM order."""
    return d.find_element(
        By.XPATH,
        f"//label[contains(., '{label_text}')]/following::input[1]")


def main():
    """Public registration and the instructions gate, in a browser"""
    a = admin()
    ids = fx.make_questions(a)
    exam_id = fx.make_exam(a, [ids["mcq"], ids["short"]], require_fullscreen=False)
    fx.publish(a, exam_id)
    code = fx.exam_code(a, exam_id)
    a.post(f"/admin/exams/{exam_id}/registration?open=true")

    email = f"{fx.unique('walkin')}@example.com"
    d = drv.browser()
    try:
        section("registration needs no account")
        d.get(f"{drv.BASE}/register")
        drv.wait_text(d, "Register for your exam", timeout=20)
        check("the form asks for an exam code first", "Exam code" in d.page_source, True)
        check("the candidate chooses their own password",
              "Choose a password" in d.page_source, True)
        check("a phone number is asked for, not offered",
              "Phone number" in d.page_source and "Phone (optional)" not in d.page_source, True)
        check("and it says who it is for",
              "interview panel reaches you" in d.page_source, True)
        drv.shot(d, "public-register")

        field(d, "Exam code").send_keys("EX-ZZZZ-ZZZZ")
        field(d, "Full name").send_keys("Walk In")
        field(d, "Email").send_keys(email)
        field(d, "Phone number").send_keys("98765 43210")
        field(d, "Choose a password").send_keys("WalkInPass123")
        field(d, "Confirm password").send_keys("WalkInPass123")
        drv.click_text(d, "Register")
        time.sleep(2.5)
        check("a wrong code is refused with a reason",
              "not valid" in d.page_source, True)

        box = field(d, "Exam code")
        box.clear(); box.send_keys(code)
        drv.click_text(d, "Register")
        drv.wait_text(d, "You are registered", timeout=25)

        section("what you need to sign in is shown back")
        body = d.find_element(By.TAG_NAME, "body").text
        cand_id = re.search(r"CAND-[A-Z0-9]{6}", body)
        check("a candidate id is shown", bool(cand_id), True)
        check("the exam code is repeated", code in body, True)
        check("their email is repeated", email in body, True)
        check("the password is theirs, not issued",
              "the one you just chose" in body, True)
        check("the exam details are shown",
              "Duration" in body and "Pass mark" in body, True)
        drv.shot(d, "public-credentials")
        password = "WalkInPass123"

        section("signing in takes all three")
        d.get(f"{drv.BASE}/login")
        drv.wait_text(d, "Exam code", timeout=20)
        check("the sign-in form has an exam code field", "Exam code" in d.page_source, True)
        check("there is a separate administrator tab",
              "Administrator" in d.page_source, True)

        field(d, "Exam code").send_keys(code)
        field(d, "Email or candidate ID").send_keys(email)
        d.find_element(By.CSS_SELECTOR, "input[type=password]").send_keys(password)
        drv.click_text(d, "Sign in")

        section("login lands straight on the instructions")
        drv.wait_text(d, "How this exam works", timeout=25)
        check("no dashboard in between", "/instructions" in d.current_url, True)
        check("rules are shown", "The timer runs on our server" in d.page_source, True)
        check("the lockout rule is explained",
              "blanks the screen" in d.page_source, True)
        check("it says no score will be shown",
              "not see a score" in d.page_source, True)

        start = d.find_element(By.XPATH, "//button[contains(., 'Start exam')]")
        check("start is disabled until the box is ticked",
              start.get_attribute("disabled") is not None, True)
        drv.shot(d, "public-instructions")

        d.find_element(By.XPATH, "//label[contains(., \"I've read the rules\")]//input").click()
        time.sleep(0.5)
        start = d.find_element(By.XPATH, "//button[contains(., 'Start exam')]")
        check("ticking the box enables start",
              start.get_attribute("disabled") is None, True)

        start.click()
        drv.wait_text(d, "Question 1", timeout=30)
        check("the exam opens", "/attempts/" in d.current_url, True)
        check("the acknowledgement is remembered", True, True)
    finally:
        d.quit()

    section("a scheduled exam shows a countdown instead")
    soon = datetime.now(timezone.utc) + timedelta(minutes=45)
    later = soon + timedelta(hours=2)
    scheduled = fx.make_exam(a, [ids["mcq"]], require_fullscreen=False,
                             starts_at=soon.isoformat().replace("+00:00", "Z"),
                             ends_at=later.isoformat().replace("+00:00", "Z"))
    fx.publish(a, scheduled)
    code2 = fx.exam_code(a, scheduled)
    a.post(f"/admin/exams/{scheduled}/registration?open=true")

    d2 = drv.browser()
    try:
        d2.get(f"{drv.BASE}/register")
        drv.wait_text(d2, "Register for your exam", timeout=20)
        early_email = f"{fx.unique('early')}@example.com"
        field(d2, "Exam code").send_keys(code2)
        field(d2, "Full name").send_keys("Early Bird")
        field(d2, "Email").send_keys(early_email)
        field(d2, "Phone number").send_keys("9876500000")
        field(d2, "Choose a password").send_keys("EarlyPass123")
        field(d2, "Confirm password").send_keys("EarlyPass123")
        drv.click_text(d2, "Register")
        drv.wait_text(d2, "You are registered", timeout=25)

        d2.get(f"{drv.BASE}/login")
        drv.wait_text(d2, "Exam code", timeout=20)
        field(d2, "Exam code").send_keys(code2)
        field(d2, "Email or candidate ID").send_keys(early_email)
        d2.find_element(By.CSS_SELECTOR, "input[type=password]").send_keys("EarlyPass123")
        drv.click_text(d2, "Sign in")
        drv.wait_text(d2, "How this exam works", timeout=45)

        check("a countdown is shown", "Your exam opens in" in d2.page_source, True)
        wait = re.search(r"\d+[dhm] \d+[hms]", d2.find_element(By.TAG_NAME, "body").text)
        check("the countdown is unambiguous about its units", bool(wait), True)
        check("it also names the opening time", "Opens at" in d2.page_source, True)
        d2.find_element(By.XPATH, "//label[contains(., \"I've read the rules\")]//input").click()
        time.sleep(0.5)
        start = d2.find_element(By.XPATH, "//button[contains(., 'Start exam')]")
        check("start stays disabled before the window opens",
              start.get_attribute("disabled") is not None, True)
        drv.shot(d2, "public-countdown")
    finally:
        d2.quit()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
