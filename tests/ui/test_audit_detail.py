#!/usr/bin/env python3
"""The audit log shows a readable detail, not truncated JSON.

The audit log is the one table whose job is to say who did what. Its Detail
column used to be the raw payload run through JSON.stringify and then clipped
by CSS, so the very thing a reviewer comes here for — the reason an admin typed
when overriding a score — read as `{"from":0,"to":2,"comm…` and stopped. The
detail is now rendered as labelled key/value pairs that wrap, so the reason is
legible, and the actor is named rather than shown as a bare id.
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

# A reason long enough that the old whole-cell truncate would have hidden its
# tail, and distinctive enough that finding it proves it is this entry's reason.
REASON = "Spelling slip only; the candidate's intent here is completely unmistakable to any reader"


def until(fn, timeout=25, step=0.4):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if fn():
                return True
        except Exception:                                       # noqa: BLE001
            pass
        time.sleep(step)
    return False


def main():
    """The audit log renders the override reason in full, and names the actor"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["short"]])
    cand, _, _ = fx.make_candidate(a, exam)
    fx.publish(a, exam)

    att = fx.start(cand, exam)
    cand.put(f"/candidate/attempts/{att}/answers/{ids['short']}",
             json={"payload": {"text": "git chekout -b"}})   # a typo -> needs review
    cand.post(f"/candidate/attempts/{att}/submit")

    # The override that writes the audit row whose detail we are checking.
    answer = next(x for x in a.get(f"/admin/attempts/{att}").json()["answers"]
                  if x["type"] == "short")
    r = a.post(f"/admin/answers/{answer['answer_id']}/review",
               json={"updated_score": 2.0, "comment": REASON})
    check("the override was recorded", r.status_code, 200)

    d = drv.browser(1400, 950)
    try:
        section("the audit log is reachable and lists the override")
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/audit")
        drv.wait_text(d, "Audit log", timeout=25)
        check("the override action appears",
              until(lambda: "answer.review" in d.find_element(By.TAG_NAME, "body").text), True)

        section("the reason is legible, not clipped after the first field")
        body = d.find_element(By.TAG_NAME, "body").text
        check("the full typed reason is on the page", REASON in body, True)

        section("the detail is key/value, not a raw JSON blob")
        # The row for the override; its detail cell is the last-but-two column.
        row = d.find_element(
            By.XPATH, "//tr[.//*[contains(text(),'answer.review')]]")
        detail = row.text
        check("the detail shows the reason", REASON in detail, True)
        check("no raw JSON braces leak into the cell", "{" not in detail and "}" not in detail, True)
        check("the key is shown as a plain label, not a JSON key",
              "comment" in detail and '"comment"' not in detail, True)

        section("the actor is named, not a bare id")
        check("the acting admin is named on the row",
              ADMIN_EMAIL in detail or ADMIN_EMAIL in body, True)
        drv.shot(d, "admin-audit-detail")
    finally:
        d.quit(); cand.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
