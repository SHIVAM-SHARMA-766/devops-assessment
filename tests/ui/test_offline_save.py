#!/usr/bin/env python3
"""An answer typed during a network blip is held, not lost.

Autosave fires as the candidate works. If one of those saves meets a dead
connection, the old behaviour dropped it: the answer lived only in the browser
until the candidate happened to edit that question again, and a submit in
between handed in a paper missing it. Now a failed save is held with its exact
payload and replayed the moment the connection returns.

Driven for real: the browser is put offline with the DevTools protocol, an
answer is changed, and the server is checked (through a separate candidate
session that is still online) to confirm it did not arrive — then the browser
is brought back and the server is checked again to confirm it did.
"""
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import Api, admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")
PASSWORD = "CandPass12345"


def saved_option(capi: Api, attempt_id: int, question_id: int):
    """What option the server currently has recorded for this question."""
    payload = capi.get(f"/candidate/attempts/{attempt_id}")
    for q in payload.json()["questions"]:
        if q["question_id"] == question_id:
            return (q.get("answer") or {}).get("option_id")
    return None


def main():
    """A save that meets a dead connection is held and replayed on reconnect"""
    a = admin()
    ids = fx.make_questions(a)
    mcq = ids["mcq"]
    pwd_id = ids["mcq_options"]["pwd"]
    ls_id = ids["mcq_options"]["ls"]
    exam_id = fx.make_exam(a, [mcq], duration_minutes=90,
                           require_fullscreen=False, shuffle_questions=False,
                           shuffle_options=False)
    email = f"{fx.unique('offline')}@example.com"
    uid = a.post("/admin/candidates", params={
        "email": email, "full_name": "Offline Candidate",
        "password": PASSWORD}).json()["id"]
    fx.assign(a, exam_id, [uid])
    fx.publish(a, exam_id)
    code = fx.exam_code(a, exam_id)

    # A second candidate session, kept online, to watch what the server receives.
    watcher = Api()
    watcher.login(email, PASSWORD, code)

    d = drv.browser()
    try:
        section("the candidate answers while online")
        drv.login(d, email, PASSWORD, code)
        drv.wait_text(d, "How this exam works", timeout=25)
        d.find_element(By.XPATH,
                       "//label[contains(., \"I've read the rules\")]//input").click()
        time.sleep(0.4)
        drv.click_text(d, "Start exam")
        drv.wait_text(d, "Question 1", timeout=30)
        att_id = int(re.search(r"/attempts/(\d+)", d.current_url).group(1))

        d.find_element(By.XPATH, "//label[contains(normalize-space(.), 'pwd')]").click()
        online_saved = None
        for _ in range(10):
            if saved_option(watcher, att_id, mcq) == pwd_id:
                online_saved = pwd_id
                break
            time.sleep(0.5)
        check("the first answer reaches the server", online_saved, pwd_id)

        section("the connection drops and the answer is changed")
        d.set_network_conditions(offline=True, latency=0,
                                 download_throughput=0, upload_throughput=0)
        d.find_element(By.XPATH, "//label[contains(normalize-space(.), 'ls')]").click()
        # Give the failed save a moment to be caught and held.
        time.sleep(2.5)
        check("the runner says the work is held, not lost",
              "held" in d.page_source.lower() or "reconnect" in d.page_source.lower(), True)
        check("and the server still has the old answer, not the change",
              saved_option(watcher, att_id, mcq), pwd_id)

        section("the connection returns and the held answer is replayed")
        d.delete_network_conditions()
        replayed = None
        for _ in range(30):            # window 'online' is immediate; sync is the 15s backstop
            if saved_option(watcher, att_id, mcq) == ls_id:
                replayed = ls_id
                break
            time.sleep(1)
        check("the changed answer reaches the server on its own", replayed, ls_id)
    finally:
        try:
            d.delete_network_conditions()
        except Exception:
            pass
        d.quit()
    watcher.close()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
