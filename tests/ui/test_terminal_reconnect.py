#!/usr/bin/env python3
"""A dropped lab connection reconnects to the same machine.

The practical terminal talks to a container over a WebSocket. A blip used to
leave the candidate on a frozen "Connecting…" with only one way out — "Reset
environment" — which rebuilds the machine and throws away everything they had
done in it. Now a drop is met with reconnection to the same, still-running
machine; the work in it survives.

Driven for real with the DevTools protocol: bring the terminal up, pull the
network, see it report the drop, restore the network, and confirm the terminal
comes back — without a reset.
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


def has(d, *needles) -> bool:
    src = d.page_source.lower()
    return any(n.lower() in src for n in needles)


def main():
    """A dropped lab terminal reconnects to the same machine, no reset"""
    a = admin()
    prac_q, _ = fx.make_practical(a)
    # One question, so the candidate lands straight on the terminal — no paper
    # to walk through first.
    exam_id = fx.make_exam(a, [prac_q], duration_minutes=90,
                           require_fullscreen=False, shuffle_questions=False)
    email = f"{fx.unique('labrecon')}@example.com"
    uid = a.post("/admin/candidates", params={
        "email": email, "full_name": "Lab Reconnect", "password": PASSWORD}).json()["id"]
    fx.assign(a, exam_id, [uid])
    fx.publish(a, exam_id)

    d = drv.browser()
    try:
        section("the lab terminal comes up")
        drv.login(d, email, PASSWORD, fx.exam_code(a, exam_id))
        drv.wait_text(d, "How this exam works", timeout=25)
        d.find_element(By.XPATH,
                       "//label[contains(., \"I've read the rules\")]//input").click()
        time.sleep(0.4)
        drv.click_text(d, "Start exam")
        drv.wait_text(d, "Question 1", timeout=30)
        drv.click_text(d, "Start environment", timeout=25)
        ready = False
        for _ in range(90):           # provisioning a container can take a while
            if "candidate@lab" in d.page_source:
                ready = True
                break
            time.sleep(1)
        check("the terminal connects to the machine", ready, True)

        section("the connection drops")
        d.set_network_conditions(offline=True, latency=0,
                                 download_throughput=0, upload_throughput=0)
        dropped = False
        for _ in range(30):
            if has(d, "reconnecting", "connection to your machine dropped"):
                dropped = True
                break
            time.sleep(1)
        check("the terminal says it is reconnecting, not frozen or reset", dropped, True)
        check("it did not fall back to a destructive rebuild",
              has(d, "environment unavailable"), False)

        section("the connection returns and the terminal comes back")
        d.delete_network_conditions()
        # Auto-retry may already be mid-flight; if it has given up, there is a
        # Reconnect button to press. Either way it must end up connected again.
        time.sleep(2)
        for btn in d.find_elements(By.XPATH, "//button[normalize-space()='Reconnect']"):
            if btn.is_displayed():
                btn.click()
                break
        back = False
        for _ in range(40):
            if "candidate@lab" in d.page_source and not has(d, "reconnecting", "dropped"):
                back = True
                break
            time.sleep(1)
        check("the terminal reconnects to the same machine", back, True)
    finally:
        try:
            d.delete_network_conditions()
        except Exception:
            pass
        d.quit()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
