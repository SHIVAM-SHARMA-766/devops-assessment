#!/usr/bin/env python3
"""How the application behaves for a person, in a real browser.

The other browser suites check that features work. This one checks the things
that decide whether somebody can use them: whether a form can be completed from
the keyboard, whether a screen reader is told anything, whether the page holds
together on a phone, whether an error says what to do, and whether the console
is quiet.

It matters more here than in most applications. A candidate sitting an exam
cannot open a second tab to look something up, cannot ask the invigilator to
read the screen for them, and cannot come back tomorrow. Whatever the page does
badly, it does to somebody once, under time pressure.
"""
import os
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
from selenium.webdriver.common.keys import Keys

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")

PHONE = (390, 844)          # iPhone 12
TABLET = (820, 1180)        # iPad
DESKTOP = (1440, 950)

# Messages a browser logs that say nothing about this application.
IGNORABLE = ("favicon", "manifest.json", "Failed to load resource: the server "
             "responded with a status of 401", "DevTools")


def console_problems(d) -> list[str]:
    return [entry["message"] for entry in d.get_log("browser")
            if entry["level"] == "SEVERE"
            and not any(noise in entry["message"] for noise in IGNORABLE)]


def content(d) -> str:
    """The part of the page that is the page.

    `main` where there is one. Writing every check against `main` alone was a
    mistake worth keeping a note about: the public pages had no such landmark,
    so the checks found nothing and passed by finding nothing.
    """
    return "main" if d.find_elements(By.TAG_NAME, "main") else "body"


def unlabelled(d) -> list[str]:
    """Inputs a screen reader would announce as nothing at all.

    An input counts as labelled by a <label for>, a wrapping label, an
    aria-label, an aria-labelledby or — at a push — a placeholder.
    """
    return d.execute_script("""
      const out = [];
      const root = document.querySelector(arguments[0]);
      for (const el of root.querySelectorAll(
              'input:not([type=hidden]), select, textarea')) {
        if (el.offsetParent === null) continue;
        const byFor = el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        const labelled = byFor || el.closest('label')
          || el.getAttribute('aria-label') || el.getAttribute('aria-labelledby')
          || el.getAttribute('placeholder') || el.getAttribute('title');
        if (!labelled) out.push(el.outerHTML.slice(0, 120));
      }
      return out;
    """, content(d))


def overflows(d) -> bool:
    """Is the page wider than the window? Horizontal scroll on a phone."""
    return d.execute_script(
        "return document.documentElement.scrollWidth > window.innerWidth + 2")


def small_text(d) -> list[str]:
    """Body text under 12px, which is below what people can read on a phone."""
    return d.execute_script("""
      const out = [];
      const root = document.querySelector(arguments[0]);
      for (const el of root.querySelectorAll('p, span, td, li')) {
        if (el.offsetParent === null || !el.textContent.trim()) continue;
        const size = parseFloat(getComputedStyle(el).fontSize);
        if (size && size < 12) out.push(`${size}px: ${el.textContent.trim().slice(0, 40)}`);
      }
      return out.slice(0, 5);
    """, content(d))


def main():
    """Keyboard, screen reader, small screens and honest errors"""
    a = admin()
    ids = fx.make_questions(a)
    exam_id = fx.make_exam(a, [ids["mcq"], ids["short"]], duration_minutes=60)
    fx.publish(a, exam_id)
    a.post(f"/admin/exams/{exam_id}/registration?open=true")
    code = fx.exam_code(a, exam_id)

    d = drv.browser()
    try:
        section("signing in without a mouse")
        d.get(f"{drv.BASE}/login")
        drv.wait(d, "input[autocomplete=username]")
        check("the page says what it is before anything else",
              bool(d.find_elements(By.TAG_NAME, "h1")), True)
        check("every field is announced as something", unlabelled(d), [])

        # Tab from the top and see whether the form can actually be completed.
        body = d.find_element(By.TAG_NAME, "body")
        body.send_keys(Keys.TAB)
        reachable, seen = [], set()
        for _ in range(25):
            el = d.switch_to.active_element
            mark = el.get_attribute("outerHTML")[:60]
            if mark in seen:
                break
            seen.add(mark)
            reachable.append(el.tag_name)
            el.send_keys(Keys.TAB)
        check("the focus order reaches the form and the button",
              {"input", "button"} <= set(reachable), True)
        check("focus is visible where it lands",
              d.execute_script(
                  "const s = getComputedStyle(document.activeElement, ':focus-visible');"
                  "return !!(s.outlineStyle !== 'none' || s.boxShadow !== 'none');"), True)

        section("a sign-in that fails says so out loud")
        drv.click_text(d, "Administrator")
        time.sleep(0.3)
        drv.fill(d, "input[autocomplete=username]", ADMIN_EMAIL)
        drv.fill(d, "input[type=password]", "definitely-not-the-password")
        drv.click_text(d, "Sign in")
        time.sleep(1.5)
        alerts = d.find_elements(By.CSS_SELECTOR, "[role=alert]")
        check("the failure is announced, not just coloured red", bool(alerts), True)
        check("it does not say which half was wrong",
              all("password" not in el.text.lower().replace("password.", "")
                  or "email" in el.text.lower() for el in alerts), True)
        check("and the page did not navigate away", "/login" in d.current_url, True)

        section("registering on a phone")
        d.set_window_size(*PHONE)
        d.get(f"{drv.BASE}/register")
        drv.wait_text(d, "exam code", timeout=20)
        check("nothing spills off the side of the screen", overflows(d), False)
        check("every field is still announced", unlabelled(d), [])
        check("the text is big enough to read", small_text(d), [])
        check("the form is inside a landmark a screen reader can jump to",
              bool(d.find_elements(By.TAG_NAME, "main")), True)
        check("the primary action is reachable without pinching",
              all(b.size["height"] >= 36 for b in d.find_elements(By.CSS_SELECTOR, "button")
                  if b.is_displayed()), True)
        drv.shot(d, "ux-register-phone")

        section("what a candidate is told when the code is wrong")
        typed = f"{fx.unique('ux')}@example.com"
        for box in [e for e in d.find_elements(By.CSS_SELECTOR, "input") if e.is_displayed()]:
            kind = (box.get_attribute("type") or "text").lower()
            classes = box.get_attribute("class") or ""
            if kind == "email":
                box.send_keys(typed)
            elif kind == "password":
                box.send_keys("CandPass12345")          # and the confirm box
            elif "uppercase" in classes:
                box.send_keys("NOTACODE")
            elif kind == "tel":
                box.send_keys("9876500000")
            else:
                box.send_keys("Test Person")
        drv.click_text(d, "Register")
        time.sleep(2)
        message = " ".join(e.text for e in d.find_elements(By.CSS_SELECTOR, "[role=alert]"))
        check("a wrong code is explained", bool(message.strip()), True)
        check("in words, not a status code",
              any(c.isalpha() for c in message) and "404" not in message, True)
        check("and what they typed is still there, to fix rather than retype",
              typed in [e.get_attribute("value")
                        for e in d.find_elements(By.CSS_SELECTOR, "input")], True)

        section("the admin console on a tablet")
        d.set_window_size(*TABLET)
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        drv.wait_text(d, "Dashboard", timeout=25)
        check("the console does not scroll sideways", overflows(d), False)
        check("navigation is still reachable",
              bool(d.find_elements(By.CSS_SELECTOR, "aside nav a, button[aria-label*='enu']")), True)
        drv.shot(d, "ux-admin-tablet")

        d.set_window_size(*DESKTOP)
        for path, heading in (("/admin/exams", "Exams"), ("/admin/questions", "Question bank")):
            d.get(f"{drv.BASE}{path}")
            drv.wait_text(d, heading, timeout=25)
            check(f"a long table does not push {heading} sideways", overflows(d), False)

        # The bank's table genuinely does not fit beside the rail, and that is
        # fine: it scrolls inside its own card. A screen-reader-only header cell
        # used to escape that and take the whole page with it.
        # The heading arrives before the rows do, and the check below is about
        # the table.
        drv.wait_rows(d, 1, timeout=20)
        check("the widest table scrolls inside its card instead",
              d.execute_script(
                  "const t = document.querySelector('main table');"
                  "if (!t) return false;"
                  "const w = t.closest('.overflow-x-auto');"
                  "return !!w && w.scrollWidth >= w.clientWidth"), True)
        d.set_window_size(1150, 900)
        d.get(f"{drv.BASE}/admin/questions")
        drv.wait_text(d, "Question bank", timeout=25)
        check("and still does when there is less room", overflows(d), False)
        d.set_window_size(*DESKTOP)

        section("a dialog names itself, keeps focus, and gives it back")
        d.get(f"{drv.BASE}/admin/questions")
        drv.wait_text(d, "Question bank", timeout=25)
        trigger = d.find_element(
            By.XPATH, "//p[contains(normalize-space(.),'Subjects')]/button[normalize-space()='manage']")
        trigger.click()
        drv.wait(d, "[role=dialog]")
        in_dialog = ("return document.querySelector('[role=dialog]')"
                     ".contains(document.activeElement)")
        check("the dialog is announced by a non-empty title",
              d.execute_script(
                  "const d=document.querySelector('[role=dialog]');"
                  "const e=d&&document.getElementById(d.getAttribute('aria-labelledby'));"
                  "return !!(e&&e.textContent.trim())"), True)
        check("focus moved into the dialog when it opened",
              d.execute_script(in_dialog), True)
        # Tab right round the dialog; focus must never land on the page behind.
        escaped = False
        for _ in range(25):
            d.switch_to.active_element.send_keys(Keys.TAB)
            if not d.execute_script(in_dialog):
                escaped = True
                break
        check("Tab never leaves the dialog", escaped, False)
        d.switch_to.active_element.send_keys(Keys.ESCAPE)
        time.sleep(0.4)
        check("Escape closes it", bool(d.find_elements(By.CSS_SELECTOR, "[role=dialog]")), False)
        check("and focus returns to the page, not the top",
              d.execute_script(
                  "return !!document.activeElement "
                  "&& document.activeElement.tagName.toLowerCase() !== 'body'"), True)

        section("nothing broken in the console")
        # Drain first: the 404 from the wrong exam code above is the server
        # answering correctly, and would otherwise be counted here as a fault.
        console_problems(d)
        # A React error, a failed chunk or an unhandled rejection all land here,
        # and all of them look to a candidate like the page simply stopped.
        for path in ("/admin", "/admin/exams", "/admin/questions", "/admin/settings/mail"):
            d.get(f"{drv.BASE}{path}")
            time.sleep(1.2)
        check("no severe console errors while moving around the console",
              console_problems(d), [])

        section("a page that does not exist")
        d.get(f"{drv.BASE}/admin/exams/99999999")
        time.sleep(2)
        text = d.find_element(By.TAG_NAME, "body").text
        check("something is on the screen rather than nothing", len(text.strip()) > 20, True)
        check("and a way back", "back" in text.lower() or "exams" in text.lower(), True)

    finally:
        d.quit()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
