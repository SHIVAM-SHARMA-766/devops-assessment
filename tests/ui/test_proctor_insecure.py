#!/usr/bin/env python3
"""An invigilated exam opened over an insecure (http) connection.

Browsers only hand over a camera, microphone or screen on a secure origin. Over
plain http `navigator.mediaDevices` is not there at all, so "Allow and start"
can only throw — and the gate used to then tell the candidate to fix it in the
browser's address bar, which does nothing, because this is not a permission the
candidate ever refused. It is the page.

The test harness runs on localhost, which the browser treats as secure however
it is served, so there is no way to reach this state by serving the page
differently. Instead the candidate's Chromium is told to report an insecure
context before any page script runs — exactly what a real browser reports on
http://a-lan-address — and the gate is checked against that.

What it guards: a candidate on an http deployment is told the true thing (the
connection is not secure, they cannot fix it from here) and is sent straight to
the one way forward, a person, rather than offered a button that only fails and
advice that cannot help.
"""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By

INSECURE = "Object.defineProperty(window, 'isSecureContext', " \
           "{ configurable: true, get: () => false });"


def body(d):
    return d.find_element(By.TAG_NAME, "body").text


def press(d, label, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for b in d.find_elements(By.TAG_NAME, "button"):
            try:
                if label.lower() in b.text.strip().lower():
                    d.execute_script("arguments[0].click()", b)
                    return True
            except Exception:                                   # noqa: BLE001
                pass
        time.sleep(0.4)
    return False


def until(fn, timeout=25, step=0.5):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if fn():
                return True
        except Exception:                                       # noqa: BLE001
            pass
        time.sleep(step)
    return False


def events(a, attempt_id):
    return [e["type"] for e in a.get(f"/admin/attempts/{attempt_id}").json()["events"]]


def main():
    """The gate over http: honest, and a way out that is a person"""
    a = admin()
    ids = fx.make_questions(a)
    watched = fx.make_exam(a, [ids["mcq"], ids["short"]], require_camera=True,
                           require_mic=True, require_fullscreen=False,
                           shuffle_questions=False)
    fx.publish(a, watched)
    cand_api, _, email = fx.make_candidate(a, watched)

    c = drv.browser(1200, 900)
    try:
        # Report an insecure context before any page script runs, on every
        # navigation — what a real browser reports on an http LAN address.
        c.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": INSECURE})

        section("the browser really is reporting an insecure context")
        drv.login(c, email, fx.CANDIDATE_PASSWORD, fx.exam_code(a, watched))
        check("isSecureContext is false, as it would be over http",
              c.execute_script("return window.isSecureContext"), False)

        section("the candidate reaches the gate as usual")
        drv.wait_text(c, "How this exam works", timeout=25)
        c.find_element(By.XPATH,
            "//label[contains(., \"I've read the rules\")]//input").click()
        time.sleep(0.4)
        drv.click_text(c, "Start exam")
        # "This exam is invigilated" is on the instructions card too, so it is a
        # poor signal for having left it. The live strip's wording only exists
        # once the runner itself has mounted and the gate is drawn over it.
        check("the gate appears",
              until(lambda: "can be viewed live" in body(c), timeout=30), True)

        section("it tells the truth about why nothing can be shared")
        text = body(c)
        check("it names the insecure connection",
              "not on a secure (https) connection" in text, True)
        check("it names what the exam wanted", "your camera and microphone" in text, True)
        check("it says the candidate cannot fix it from here",
              "cannot fix this from here" in text.lower(), True)

        # The paper is in the DOM behind the gate, as it is for any gated exam;
        # what matters is that the gate covers it, not that it is absent.
        covered = c.execute_script("""
            const el = [...document.querySelectorAll('h2')]
                .find(e => e.textContent.includes('Current working directory'));
            if (!el) return true;
            const r = el.getBoundingClientRect();
            const top = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
            return top ? top.closest('.fixed') !== null : true;
        """)
        check("the paper cannot be read behind the gate", covered, True)

        section("it does not offer a button that can only fail")
        # "Allow and start" calls getUserMedia, which is not even defined here,
        # so offering it would be offering a dead end dressed as the way in.
        check("there is no 'Allow and start'",
              any("allow and start" in b.text.strip().lower()
                  for b in c.find_elements(By.TAG_NAME, "button")), False)
        # The old copy pointed at the address bar. Over http that is a lie: the
        # candidate refused nothing, so there is nothing there to allow.
        check("it does not send them to the address bar",
              "address bar" in text.lower(), False)

        section("it sends them straight to the one way forward, a person")
        check("the way out is offered without a failed attempt first",
              press(c, "Tell the invigilator"), True)
        c.find_elements(By.CSS_SELECTOR, "textarea")[-1].send_keys(
            "The exam link is plain http, so my camera will not turn on.")
        check("there is a way to send it", press(c, "Send to the invigilator"), True)
        check("and the candidate is told a person has to answer",
              until(lambda: "Waiting for the invigilator" in body(c)), True)
        drv.shot(c, "ui-proctor-insecure")

        section("the asking is on the record for the invigilator")
        attempt = next(x["attempt_id"] for x in
                       a.get(f"/admin/exams/{watched}/monitor").json()["candidates"]
                       if x["email"] == email)
        check("the help request is recorded",
              until(lambda: "PROCTOR_HELP_REQUESTED" in events(a, attempt), timeout=20), True)
    finally:
        c.quit(); cand_api.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
