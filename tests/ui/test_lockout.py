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

# The app holds a blur for 2.5s before reporting it; wait past that.
BLUR_WAIT = 4.0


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


def right_click(d):
    d.execute_script("""
        document.dispatchEvent(new MouseEvent('contextmenu',
            {bubbles: true, cancelable: true}));
    """)


def swallowed(d, key, ctrl=False, shift=False, alt=False):
    """Fire a keydown and say whether the page cancelled it."""
    return d.execute_script("""
        const e = new KeyboardEvent('keydown', {
            key: arguments[0], ctrlKey: arguments[1], shiftKey: arguments[2],
            altKey: arguments[3], bubbles: true, cancelable: true});
        window.dispatchEvent(e);
        return e.defaultPrevented;
    """, key, ctrl, shift, alt)


def press(d, key, ctrl=False, shift=False):
    """Fire the keydown the browser fires, without asking it to open anything."""
    d.execute_script("""
        window.dispatchEvent(new KeyboardEvent('keydown', {
            key: arguments[0], ctrlKey: arguments[1], shiftKey: arguments[2],
            bubbles: true, cancelable: true}));
    """, key, ctrl, shift)


def blur(d, focused=False):
    """Lose the window's focus while the page stays visible.

    This is what opening devtools, a print dialog or a password manager does —
    the exam is still on screen, so visibilitychange never fires.
    """
    d.execute_script("document.hasFocus = () => arguments[0];"
                     "window.dispatchEvent(new Event('blur'));", focused)


def refocus(d):
    d.execute_script("document.hasFocus = () => true;"
                     "window.dispatchEvent(new Event('focus'));")


def violations(a, exam_id, email):
    rows = a.get(f"/admin/exams/{exam_id}/monitor").json()["candidates"]
    return next(c for c in rows if c["email"] == email)["violations"]


def counted(a, exam_id, email):
    """The violation count, with the events behind it.

    A bare number is a useless thing to fail on: "got 2 want 1" says something
    was counted and not what, so the same failure on a machine you cannot
    reproduce on tells you nothing. The events come back with it, and the
    checks that care about an exact count compare against a number while
    printing the list.
    """
    rows = a.get(f"/admin/exams/{exam_id}/monitor").json()["candidates"]
    row = next(c for c in rows if c["email"] == email)
    if not row["attempt_id"]:
        return row["violations"], []
    events = a.get(f"/admin/attempts/{row['attempt_id']}").json()["events"]
    return row["violations"], [e["type"] for e in events]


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

        section("no shortcut works during the exam")
        # "Shortcuts are off" is a rule a candidate can follow. A list of the
        # ones that happen to open a browser panel is not.
        for label, args in [("F12", ("F12", False, False)),
                            ("Ctrl+Shift+C", ("C", True, True)),
                            ("Ctrl+Shift+I", ("I", True, True)),
                            ("Ctrl+U", ("u", True, False)),
                            ("Ctrl+P", ("p", True, False)),
                            ("Ctrl+S", ("s", True, False)),
                            ("Ctrl+F", ("f", True, False))]:
            check(f"{label} is swallowed",
                  swallowed(d, args[0], ctrl=args[1], shift=args[2]), True)
        check("a plain letter still reaches the page", swallowed(d, "q"), False)
        check("the candidate is told why nothing happened",
              "shortcuts are switched off" in d.page_source.lower(), True)

        section("the context menu is off too")
        right_click(d)
        time.sleep(0.3)
        check("right click is refused", "Right click is switched off" in d.page_source, True)
        check("and none of it counted", violations(a, exam_id, email), 0)

        section("a devtools shortcut is not a violation")
        # Ctrl+Shift+C opens the console, which blurs the window while the exam
        # is still on screen. Counting that flagged candidates who pressed it by
        # accident — the complaint this section exists for.
        press(d, "C", ctrl=True, shift=True)
        time.sleep(0.3)
        check("the candidate is told the shortcut is off",
              "switched off during the exam" in d.page_source, True)
        check("no lockout for a keystroke", locked(d), False)
        blur(d)
        time.sleep(BLUR_WAIT)
        check("the blur it causes is not counted", violations(a, exam_id, email), 0)
        check("and the exam is still readable", locked(d), False)
        attempt_id = next(c["attempt_id"] for c in
                          a.get(f"/admin/exams/{exam_id}/monitor").json()["candidates"]
                          if c["email"] == email)
        kinds = [e["type"] for e in a.get(f"/admin/attempts/{attempt_id}").json()["events"]]
        check("it is still recorded, so an invigilator can see it",
              "SHORTCUT_BLOCKED" in kinds, True)
        check("and it did not go down as a violation",
              "WINDOW_BLUR" in kinds, False)
        refocus(d)

        section("focus that comes straight back is not a violation")
        # An OS notification or a click on the taskbar and back: the grace period
        # is there so a moment's blur costs nothing.
        blur(d)
        time.sleep(0.5)
        refocus(d)
        time.sleep(BLUR_WAIT)
        check("a blur that returns in time is ignored", violations(a, exam_id, email), 0)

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

        section("leaving for real still counts")
        before = violations(a, exam_id, email)
        time.sleep(1.2)                       # clear the de-duplication window
        blur(d)
        time.sleep(BLUR_WAIT)
        check("a blur nobody came back from is a violation",
              violations(a, exam_id, email), before + 1)
        refocus(d)

        section("full screen is a state, not an event")
        # The bug this replaces: full screen was only ever checked when
        # `fullscreenchange` fired. A browser that refused the request, or
        # dropped full screen during the navigation into the exam, produced no
        # event — and the candidate read the whole paper in a window.
        fs_exam = fx.make_exam(a, [ids["mcq"], ids["short"]], require_fullscreen=True,
                               violation_flag_at=3, shuffle_questions=False)
        fs_email = f"{fx.unique('fs')}@example.com"
        fs_uid = a.post("/admin/candidates", params={
            "email": fs_email, "full_name": "Fullscreen Candidate",
            "password": "CandPass12345"}).json()["id"]
        fx.assign(a, fs_exam, [fs_uid]); fx.publish(a, fs_exam)

        # A candidate session is scoped to one exam, and the sign-in page
        # redirects while one is live, so the old session goes first.
        d.get(f"{drv.BASE}/login")
        d.delete_all_cookies()
        drv.login(d, fs_email, "CandPass12345", fx.exam_code(a, fs_exam))
        drv.wait_text(d, "How this exam works", timeout=25)
        d.find_element(By.XPATH,
            "//label[contains(., \"I've read the rules\")]//input").click()
        time.sleep(0.4)
        drv.click_text(d, "Start exam")
        drv.wait_text(d, "Question 1", timeout=30)
        time.sleep(2)
        check("full screen was granted, so nothing is covered", locked(d), False)

        d.execute_script("document.exitFullscreen && document.exitFullscreen();")
        time.sleep(4)
        check("leaving full screen covers the paper", locked(d), True)
        check("and says which rule was broken",
              "left full screen" in d.page_source, True)
        check("it is counted once, not once per second",
              violations(a, fs_exam, fs_email), 1)
        time.sleep(4)
        check("still once, several seconds later",
              violations(a, fs_exam, fs_email), 1)

        section("a browser that refuses full screen is covered, not punished")
        d.execute_script("""
            Element.prototype.requestFullscreen = () => Promise.reject(new Error('refused'));
        """)
        d.refresh()
        drv.wait_text(d, "Question", timeout=25)
        time.sleep(3)
        check("the paper stays covered", locked(d), True)
        check("and it says what is needed",
              "has to be taken in full screen" in d.page_source, True)
        count, kinds = counted(a, fs_exam, fs_email)
        # Compared as a pair so a failure prints the events that produced the
        # number: the kinds are equal on both sides, so only the count decides.
        check("refusing is not the candidate's violation", (count, kinds), (1, kinds))
    finally:
        d.quit()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
