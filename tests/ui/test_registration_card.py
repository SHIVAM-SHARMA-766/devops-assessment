#!/usr/bin/env python3
"""Closing registration closes it — it does not quietly rename the code.

The registration panel carries the code and the open/closed switch together.
Closing used to send whatever sat in the code box along with it, so an
invigilator who had started editing the code and then clicked Close would
silently change the code as a side effect (and an emptied box wiped it). Close
now leaves the code alone; only Save code changes it, and an empty one is
refused.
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


def code_input(d):
    return d.find_element(By.XPATH, "//label[contains(., 'Change the code')]/following::input[1]")


def main():
    """Editing the code then clicking Close leaves the code as it was"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"]])
    fx.publish(a, exam)
    orig = f"KEEP-{fx.unique('x').split('-')[-1].upper()}"
    a.post(f"/admin/exams/{exam}/registration", params={"open": True, "code": orig})
    stored = a.get(f"/admin/exams/{exam}").json()["registration_code"]

    d = drv.browser(1300, 950)
    try:
        section("open the registration panel with a code already set")
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/exams/{exam}")
        drv.click_text(d, "Registration")
        drv.wait_text(d, "Change the code", timeout=25)

        section("edit the code box, then close registration")
        box = code_input(d)
        box.clear()
        box.send_keys("TYPED-BUT-NOT-SAVED")
        drv.click_text(d, "Close registration")
        # Let the request and reload settle.
        for _ in range(20):
            if a.get(f"/admin/exams/{exam}").json()["registration_open"] is False:
                break
            time.sleep(0.3)

        after = a.get(f"/admin/exams/{exam}").json()
        check("registration is now closed", after["registration_open"], False)
        check("the code was left exactly as it was", after["registration_code"], stored)
        drv.shot(d, "admin-registration-close-keeps-code")
    finally:
        d.quit(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
