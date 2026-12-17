#!/usr/bin/env python3
"""A bulk review that fails partway re-reads the queue; it never double-writes.

Applying a batch of review decisions is several server calls — accepts bucketed
by their question's marks, then the rejects — and each call appends to the audit
trail. If one call fails after an earlier one has already committed, there is no
way to tell from the failure whether the server applied it, so keeping the
decisions for a retry would re-send the committed ones and double their audit
rows. The queue now re-reads the server instead: whatever applied drops out
(it has a review), and only what is genuinely still unmarked comes back.

The failure is faked with Chrome's network blocking: the reject call carries
`updated_score=0`, so blocking that URL fails the reject while the accept
(`updated_score=2`) still commits — a real partial batch.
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

DIALOG = "//*[@role='dialog' or @role='alertdialog']"
ACCEPTED = "git chekout -b"      # a typo -> wrong -> needs review, we will accept
REJECTED = "git brunch create"   # also wrong, we will reject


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


def jclick(d, xpath, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        els = d.find_elements(By.XPATH, xpath)
        if els:
            d.execute_script("arguments[0].click()", els[0])
            return True
        time.sleep(0.3)
    return False


def short_answer(a, att):
    return next(x for x in a.get(f"/admin/attempts/{att}").json()["answers"]
                if x["type"] == "short")


def main():
    """A failed call mid-batch reloads the queue and does not double-apply"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["short"]])

    acc_c, _, _ = fx.make_candidate(a, exam)
    rej_c, _, _ = fx.make_candidate(a, exam)
    fx.publish(a, exam)

    att_acc = fx.start(acc_c, exam)
    acc_c.put(f"/candidate/attempts/{att_acc}/answers/{ids['short']}",
              json={"payload": {"text": ACCEPTED}})
    acc_c.post(f"/candidate/attempts/{att_acc}/submit")

    att_rej = fx.start(rej_c, exam)
    rej_c.put(f"/candidate/attempts/{att_rej}/answers/{ids['short']}",
              json={"payload": {"text": REJECTED}})
    rej_c.post(f"/candidate/attempts/{att_rej}/submit")

    d = drv.browser(1400, 950)
    try:
        section("the queue lists both answers")
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/exams/{exam}/review")
        drv.wait_text(d, "Review queue", timeout=25)
        check("the answer we will accept is listed",
              until(lambda: ACCEPTED in d.find_element(By.TAG_NAME, "body").text), True)
        check("the answer we will reject is listed", REJECTED in d.find_element(By.TAG_NAME, "body").text, True)

        section("accept one, reject the other")
        check("accept is clicked on the first",
              jclick(d, f"//tr[.//*[contains(text(),'{ACCEPTED}')]]//button[contains(.,'Accept')]"), True)
        check("reject is clicked on the second",
              jclick(d, f"//tr[.//*[contains(text(),'{REJECTED}')]]//button[contains(.,'Reject')]"), True)

        section("the reject call is made to fail, mid-batch")
        # Accept carries updated_score=2 and commits; reject carries
        # updated_score=0 and is blocked — exactly a batch that fails partway.
        d.execute_cdp_cmd("Network.enable", {})
        d.execute_cdp_cmd("Network.setBlockedURLs", {"urls": ["*updated_score=0*"]})

        check("the decision bar offers to apply",
              jclick(d, "//button[contains(normalize-space(.),'Apply') and contains(normalize-space(.),'decision')]"), True)
        check("the apply dialog opens",
              until(lambda: any(e.is_displayed() for e in d.find_elements(By.XPATH, DIALOG))), True)
        d.find_element(By.XPATH, f"{DIALOG}//textarea").send_keys(
            "Reviewed together; accept the typo, reject the other")
        check("apply is pressed",
              jclick(d, f"{DIALOG}//button[normalize-space(.)='Apply']"), True)

        section("the dialog closes and the queue is re-read from the server")
        check("the apply dialog is gone, not stuck open on an error",
              until(lambda: not any(e.is_displayed() for e in d.find_elements(By.XPATH, DIALOG)),
                    timeout=20), True)
        # Stop blocking so nothing later is affected (the reload GET is not a
        # match anyway; the separate API client is never affected by CDP).
        d.execute_cdp_cmd("Network.setBlockedURLs", {"urls": []})

        check("the accepted answer has dropped out of the queue",
              until(lambda: ACCEPTED not in d.find_element(By.TAG_NAME, "body").text, timeout=20), True)
        check("the rejected answer is still there to decide again",
              REJECTED in d.find_element(By.TAG_NAME, "body").text, True)
        drv.shot(d, "admin-review-bulk-partial")

        section("the server applied the accept exactly once, and never the reject")
        acc = short_answer(a, att_acc)
        check("the accepted answer took full marks", acc["final_score"], 2.0)
        check("and carries exactly one review, not a double-write", len(acc["reviews"]), 1)
        rej = short_answer(a, att_rej)
        check("the rejected answer was not touched", len(rej["reviews"]), 0)
        check("and still needs review", rej["needs_review"], True)
    finally:
        d.quit(); acc_c.close(); rej_c.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
