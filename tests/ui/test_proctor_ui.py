#!/usr/bin/env python3
"""Invigilation, in two real browsers at once.

There is no other way to test this. The candidate's half needs a camera and a
microphone the page can actually open; the invigilator's half needs a second
browser receiving those tracks over WebRTC. A stub on either side would prove
nothing — the thing that can break is two browsers failing to find each other.

The candidate's Chromium gets synthetic media (`media=True`), which is also the
only way past the browser's own permission prompt: nothing in Selenium can
click that.

What this suite is really guarding is the promise the gate makes to the person
sitting the exam. They are told what is captured, told nothing is kept, and
told whenever somebody is looking. Those three are checked here, on screen,
against the running app.
"""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.common.exceptions import StaleElementReferenceException
from selenium.webdriver.common.by import By

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")


def body(d):
    for _ in range(4):
        try:
            return d.find_element(By.TAG_NAME, "body").text
        except StaleElementReferenceException:
            time.sleep(0.3)
    return d.find_element(By.TAG_NAME, "body").text


def buttons(d, label):
    """Buttons whose label matches, tolerating a re-render mid-read.

    Both halves of this suite are live at the same time, so the page can
    re-render between finding an element and reading it. That is the app
    working, not a failure, so a stale handle is skipped rather than raised.
    """
    out = []
    for b in d.find_elements(By.TAG_NAME, "button"):
        try:
            if label.lower() in b.text.strip().lower():
                out.append(b)
        except StaleElementReferenceException:
            continue
    return out


def press(d, label, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        found = buttons(d, label)
        if found:
            try:
                d.execute_script("arguments[0].click()", found[0])
                return True
            except StaleElementReferenceException:
                pass
        time.sleep(0.4)
    return False


def until(fn, timeout=25, step=0.5):
    """Wait for something two browsers have to agree on before checking it."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if fn():
                return True
        except Exception:                                   # noqa: BLE001
            pass
        time.sleep(step)
    return False


def tiles(d):
    return d.execute_script("""
        return [...document.querySelectorAll('video')].map(v => ({
            stream: !!v.srcObject, w: v.videoWidth, h: v.videoHeight,
            playing: !v.paused}));
    """)


def events(a, attempt_id):
    return [e["type"] for e in a.get(f"/admin/attempts/{attempt_id}").json()["events"]]


def main():
    """Live invigilation: the gate, the live view, messages and a call"""
    a = admin()
    ids = fx.make_questions(a)

    # Camera and microphone, no screen: a headless Chromium will hand over a
    # fake display, but it picks it itself and the suite would be asserting
    # against the flag rather than the app. The screen path is covered by
    # tests/test_proctor.py on the wire, and by hand in a real browser.
    watched = fx.make_exam(a, [ids["mcq"], ids["short"]], require_camera=True,
                           require_mic=True, require_fullscreen=False,
                           shuffle_questions=False)
    fx.publish(a, watched)
    cand_api, uid, email = fx.make_candidate(a, watched)

    # And one that asked for none of it, to prove the whole thing stays out of
    # the way of an ordinary exam.
    plain = fx.make_exam(a, [ids["mcq"]], require_fullscreen=False)
    fx.publish(a, plain)
    plain_api, _, _ = fx.make_candidate(a, plain)
    fx.start(plain_api, plain)

    c = drv.browser(1200, 900, media=True)
    adm = drv.browser(1500, 950)
    try:
        section("it is said before the candidate agrees to sit")
        # Not at the gate. Somebody who will not have a camera on in the room
        # they are in should find that out while they can still say so, not one
        # click before the first question.
        drv.login(c, email, fx.CANDIDATE_PASSWORD, fx.exam_code(a, watched))
        drv.wait_text(c, "How this exam works", timeout=25)
        rules = body(c)
        check("the instructions say the exam is invigilated",
              "This exam is invigilated" in rules, True)
        check("they name what it wants", "your camera and microphone" in rules, True)
        check("and promise it is not kept", "Nothing is recorded." in rules, True)
        check("switching it off mid-exam is listed as not allowed",
              "Turning off your camera and microphone" in rules, True)
        check("nothing about a screen this exam did not ask for",
              "share a whole screen" in rules.lower(), False)
        drv.shot(c, "ui-proctor-instructions")

        section("the candidate is asked before anything is captured")
        c.find_element(By.XPATH,
            "//label[contains(., \"I've read the rules\")]//input").click()
        time.sleep(0.4)
        drv.click_text(c, "Start exam")
        # Not "This exam is invigilated": the instructions card says that too,
        # so waiting on it matches the page we are leaving.
        drv.wait_text(c, "Allow and start", timeout=30)
        attempt = next(x["attempt_id"] for x in
                       a.get(f"/admin/exams/{watched}/monitor").json()["candidates"]
                       if x["email"] == email)
        gate = c.find_element(By.XPATH, "//*[contains(., 'This exam is invigilated')][last()]")
        text = body(c)
        check("the gate says what it wants",
              "your camera and microphone" in text, True)
        # The strip used to say "your camera and screen" whatever the exam had
        # asked for. Telling somebody their screen is being watched when it is
        # not is its own kind of untrue, so the wording is built from the exam.
        check("it does not claim a screen it was not asked for",
              "camera and screen" in text, False)
        check("and the strip names the same two things",
              "Invigilated: your camera and microphone can be viewed live." in text, True)
        check("it promises nothing is recorded",
              "nothing is recorded" in text.lower(), True)
        check("it says they will be told when somebody watches",
              "told on screen whenever somebody is watching" in text, True)
        check("it says when it stops", "stops when you submit" in text, True)

        hidden = c.execute_script("""
            const el = [...document.querySelectorAll('h2')]
                .find(e => e.textContent.includes('Current working directory'));
            if (!el) return true;
            const r = el.getBoundingClientRect();
            const top = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
            return top ? top.closest('.fixed') !== null : true;
        """)
        check("the paper is not readable behind the gate", hidden, True)
        drv.shot(c, "ui-proctor-gate")

        section("allowing it starts the exam, and says so for as long as it lasts")
        check("there is a way to allow it", press(c, "Allow and start"), True)
        check("the exam opens",
              until(lambda: "Current working directory" in body(c)), True)
        check("a strip says what is on",
              until(lambda: "Invigilated" in body(c)), True)
        check("and repeats that nothing is kept",
              "Nothing is recorded." in body(c), True)
        check("nobody is watching yet",
              "watching your camera" in body(c), False)

        section("a candidate can write, but cannot ring the invigilator")
        # Asked for explicitly: messages both ways, calls only from the
        # invigilator. An exam is not a place where somebody can dial out.
        check("there is no call button on the candidate's screen",
              len(buttons(c, "Call")), 0)
        check("there is a way to ask for help", press(c, "Message the invigilator"), True)
        check("with somewhere to type it",
              len(c.find_elements(By.CSS_SELECTOR, "input.input")) > 0, True)

        section("the invigilator is offered a live view")
        drv.login(adm, ADMIN_EMAIL, ADMIN_PASSWORD)
        adm.get(f"{drv.BASE}/admin/exams/{plain}/monitor")
        drv.wait_text(adm, "Monitor", timeout=25)
        time.sleep(1.5)
        check("not on an exam that asked for nothing", len(buttons(adm, "Watch")), 0)

        adm.get(f"{drv.BASE}/admin/exams/{watched}/monitor")
        check("but on one that did", until(lambda: len(buttons(adm, "Watch")) > 0), True)

        section("the pictures arrive, browser to browser")
        press(adm, "Watch")
        check("the panel opens",
              until(lambda: "nothing is recorded" in body(adm).lower()), True)
        check("a track arrives",
              until(lambda: any(t["stream"] for t in tiles(adm)), timeout=40), True)
        check("and it is a moving picture, not a frozen one",
              until(lambda: any(t["w"] > 0 and t["playing"] for t in tiles(adm)),
                    timeout=30), True)
        check("it is labelled, so a face is not mistaken for a monitor",
              "camera" in body(adm).lower(), True)
        check("the connection reports itself live",
              until(lambda: "live" in body(adm).lower(), timeout=30), True)
        drv.shot(adm, "ui-proctor-live")

        section("the candidate is told while it is happening")
        check("the strip changes to say somebody is looking",
              until(lambda: "watching your camera" in body(c)), True)

        section("messages go both ways")
        note = "Please face the camera."
        box = adm.find_elements(By.CSS_SELECTOR, "input.input")[-1]
        box.send_keys(note)
        press(adm, "Send")
        check("the invigilator's message reaches the candidate",
              until(lambda: note in body(c)), True)
        check("and is attributed", "Invigilator:" in body(c), True)

        reply = "The screen froze for a moment."
        c.find_elements(By.CSS_SELECTOR, "input.input")[-1].send_keys(reply)
        press(c, "Send")
        check("the reply reaches the invigilator", until(lambda: reply in body(adm)), True)

        section("a call is offered, not imposed")
        press(adm, "Call")
        check("the candidate is asked", until(lambda: "wants to talk to you" in body(c)), True)
        check("they can refuse", len(buttons(c, "Not now")), 1)
        press(c, "Not now")
        check("refusing ends it", until(lambda: "wants to talk to you" not in body(c)), True)
        check("and the invigilator is back to offering, not calling",
              until(lambda: len(buttons(adm, "Call")) == 1 and
                            not buttons(adm, "Cancel the call")), True)

        section("what is kept is a note, not a picture")
        kinds = events(a, attempt)
        check("that the candidate allowed it is recorded", "PROCTOR_READY" in kinds, True)
        check("once, not on every re-render", kinds.count("PROCTOR_READY"), 1)
        check("the watching is recorded", "PROCTOR_WATCH_STARTED" in kinds, True)
        payloads = [e["payload"] for e in a.get(f"/admin/attempts/{attempt}").json()["events"]
                    if e["type"] == "PROCTOR_WATCH_STARTED"]
        check("and it holds who, not what they saw",
              all(set(p or {}) <= {"by", "user_id", "detail"} for p in payloads), True)

        section("closing the view stops it")
        press(adm, "Back to the monitor")
        check("the invigilator is back on the list",
              until(lambda: "Watch" in body(adm)), True)
        check("the candidate is told nobody is watching any more",
              until(lambda: "watching your camera" not in body(c), timeout=30), True)
        check("but is still told it can happen",
              "can be viewed live" in body(c), True)
        check("and the stopping is recorded",
              "PROCTOR_WATCH_STOPPED" in events(a, attempt), True)
    finally:
        c.quit(); adm.quit()
        cand_api.close(); plain_api.close()
        a.close()


if __name__ == "__main__":
    sys.exit(run(main))
