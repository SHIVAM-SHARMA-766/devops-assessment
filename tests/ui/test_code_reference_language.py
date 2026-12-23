#!/usr/bin/env python3
"""Dropping the reference solution's language moves the reference, not just the UI.

A programming question's reference solution has to be written in a language
candidates are allowed to use — it exists to prove the statement, tests and
languages agree. The "Written in" picker only lists allowed languages, so when
an author un-allows the language the reference was written in, a stale
reference_language would make the picker show one language while the form held
another, and the reference would still be verified — and the question saved —
against a language no candidate can touch (the server only checks the language
is real, not that it is allowed).

Un-allowing the reference's language now moves reference_language to one that is
still allowed.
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


def ref_select(d):
    return d.find_element(By.CSS_SELECTOR, "#sec-ref select")


def ref_option_values(d):
    return [o.get_attribute("value")
            for o in ref_select(d).find_elements(By.TAG_NAME, "option")]


def python_checkbox(d):
    return d.find_element(
        By.XPATH, "//tr[.//span[normalize-space()='Python 3']]//input[@type='checkbox']")


def make_programming(a):
    tag = fx.unique("prog")
    r = a.post("/admin/questions", json={
        "code": tag, "type": "programming", "difficulty": "medium",
        "title": "Second largest integer",
        "body_md": "Read N then N integers. Print the second largest.",
        "input_format": "First line N, then N integers.",
        "output_format": "A single integer.",
        "marks": 10, "tags": ["algorithms"],
        "allowed_languages": ["python", "javascript"],
        "reference_language": "python",
        "reference_solution": "import sys\nxs=sorted(set(map(int,sys.stdin.read().split()[1:])))\nprint(xs[-2])\n",
        "compare_mode": "trim",
        "test_cases": [
            {"name": "sample", "stdin": "5\n3 1 4 1 5\n", "expected_stdout": "4",
             "is_hidden": False, "weight": 0},
            {"name": "hidden-neg", "stdin": "4\n-5 -1 -3 -2\n", "expected_stdout": "-2",
             "is_hidden": True, "weight": 100},
        ],
    })
    assert r.status_code == 201, r.text
    return r.json()["id"]


def main():
    """Un-allowing Python moves the reference language off Python, and it saves that way"""
    a = admin()
    qid = make_programming(a)

    before = a.get(f"/admin/questions/{qid}").json()
    check("starts allowing python + javascript",
          sorted(before["allowed_languages"]), ["javascript", "python"])
    check("reference is written in python", before["reference_language"], "python")

    d = drv.browser(1400, 1000)
    try:
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/questions/{qid}")
        drv.wait_text(d, "Reference solution", timeout=25)
        time.sleep(0.5)

        section("the reference picker starts on Python, with Python an option")
        check("picker holds python", ref_select(d).get_attribute("value"), "python")
        check("python is among the options", "python" in ref_option_values(d), True)

        section("un-allow Python in the languages table")
        box = python_checkbox(d)
        check("python is currently allowed (checked)", box.is_selected(), True)
        # The sticky save bar sits over the foot of the page; centre the row so
        # the click lands on the checkbox and not the bar.
        d.execute_script("arguments[0].scrollIntoView({block: 'center'});", box)
        time.sleep(0.2)
        box.click()
        time.sleep(0.4)
        check("python is now unchecked", python_checkbox(d).is_selected(), False)
        check("python has left the reference options", "python" in ref_option_values(d), False)
        check("the picker no longer reads python",
              ref_select(d).get_attribute("value") != "python", True)

        section("save, and the stored reference language moved too")
        drv.click_text(d, "Save changes")
        for _ in range(30):
            if d.current_url.rstrip("/").endswith("/admin/questions"):
                break
            time.sleep(0.3)
        after = a.get(f"/admin/questions/{qid}").json()
        check("python is no longer allowed", after["allowed_languages"], ["javascript"])
        check("reference language moved to an allowed one (javascript)",
              after["reference_language"], "javascript")
        drv.shot(d, "code-reference-language-moved")
    finally:
        d.quit()


if __name__ == "__main__":
    sys.exit(run(main))
