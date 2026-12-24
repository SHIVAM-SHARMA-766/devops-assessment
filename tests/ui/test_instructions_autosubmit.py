#!/usr/bin/env python3
"""The rules page warns that the attempt auto-submits after too many exits.

The server takes an attempt out of a candidate's hands once their violation
count reaches `violation_autosubmit_at` (candidate.py). The "If you leave the
exam window" card is written to say so — "N times flags your attempt for review,
and M submits it automatically" — but the instructions endpoint never returned
`violation_autosubmit_at`, so `exam.violation_autosubmit_at > 0` was always
`undefined > 0` → false, and the auto-submit clause never showed. A candidate
learned their paper could be ended for them only when it was.

The endpoint now returns the field, so an exam configured to auto-submit says so
before the candidate agrees to sit it; one that is not stays silent.
"""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx

AUTOSUBMIT = "submits it automatically"


def open_instructions(c, a, exam_id, email):
    # Candidate sessions are scoped to one exam, so drop any existing session
    # before signing in — otherwise /login redirects straight back out and the
    # form never appears.
    c.get(f"{drv.BASE}/login")
    c.delete_all_cookies()
    c.execute_script("try { localStorage.clear(); sessionStorage.clear(); } catch (e) {}")
    drv.login(c, email, fx.CANDIDATE_PASSWORD, fx.exam_code(a, exam_id))
    drv.wait_text(c, "How this exam works", timeout=25)
    time.sleep(0.3)


def main():
    """An auto-submit exam says so on the rules page; a plain one does not"""
    a = admin()
    ids = fx.make_questions(a)
    mcq = ids["mcq"]

    auto = fx.make_exam(a, [mcq], violation_flag_at=3, violation_autosubmit_at=5)
    plain = fx.make_exam(a, [mcq], violation_flag_at=3, violation_autosubmit_at=0)
    cand, uid, email = fx.make_candidate(a)
    fx.assign(a, auto, [uid])
    fx.assign(a, plain, [uid])
    fx.publish(a, auto)
    fx.publish(a, plain)

    section("backend contract: the field the page needs is now returned")
    fx.sign_in(a, cand, auto, email)
    body = cand.get(f"/candidate/exams/{auto}/instructions").json()["exam"]
    check("instructions carries violation_autosubmit_at", body.get("violation_autosubmit_at"), 5)
    fx.sign_in(a, cand, plain, email)
    body = cand.get(f"/candidate/exams/{plain}/instructions").json()["exam"]
    check("a plain exam reports 0 (never)", body.get("violation_autosubmit_at"), 0)

    c = drv.browser(1300, 950)
    try:
        section("the auto-submit exam warns on the rules page")
        open_instructions(c, a, auto, email)
        check("the violation card is shown",
              "flags your attempt for review" in c.page_source, True)
        check("it warns the attempt auto-submits", AUTOSUBMIT in c.page_source, True)
        check("it names the threshold", "5 " + AUTOSUBMIT in c.page_source, True)
        drv.shot(c, "instructions-autosubmit-warned")

        section("the plain exam stays silent about auto-submit")
        open_instructions(c, a, plain, email)
        check("the violation card is still shown",
              "flags your attempt for review" in c.page_source, True)
        check("no auto-submit clause", AUTOSUBMIT in c.page_source, False)
        drv.shot(c, "instructions-no-autosubmit")
    finally:
        c.quit()


if __name__ == "__main__":
    sys.exit(run(main))
