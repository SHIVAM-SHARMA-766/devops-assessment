#!/usr/bin/env python3
"""A candidate who has gone quiet shows up on the monitor's attention list.

Idleness is the one attention case a test cannot sit and wait for — the
threshold is minutes. So this starts a real attempt and then backdates its
activity in the database, which is exactly what the passage of time would have
done, and checks that the live monitor notices: the candidate appears under
"Needs attention" with how long they have been quiet, and not as a flag.
"""
import os, sys, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")
ROOT = os.path.dirname(HERE)


def pg_password():
    if os.environ.get("POSTGRES_PASSWORD"):
        return os.environ["POSTGRES_PASSWORD"]
    try:
        with open(os.path.join(ROOT, ".env")) as fh:
            for line in fh:
                if line.startswith("POSTGRES_PASSWORD="):
                    return line.split("=", 1)[1].strip()
    except FileNotFoundError:
        pass
    return "assessment"


def age_out(att, minutes=11):
    """Push every sign of activity on this attempt back in time."""
    past = f"now() - interval '{minutes} minutes'"
    sql = (
        f"UPDATE exam_attempts SET started_at = {past} WHERE id = {att};"
        f"UPDATE attempt_questions SET visited_at = {past} "
        f"  WHERE attempt_id = {att} AND visited_at IS NOT NULL;"
        f"UPDATE candidate_answers SET updated_at = {past} WHERE attempt_id = {att};"
    )
    r = subprocess.run(
        ["docker", "compose", "exec", "-T", "-e", f"PGPASSWORD={pg_password()}",
         "db", "psql", "-U", "assessment", "-d", "assessment", "-c", sql],
        cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr or r.stdout


def main():
    """A quiet candidate lands on the attention list with how long they've been idle"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"], ids["short"]], require_fullscreen=False)
    cand, _, email = fx.make_candidate(a, exam)
    fx.publish(a, exam)
    att = fx.start(cand, exam)                 # in progress, nothing answered

    # Confirm the premise before the clock is touched: not idle yet.
    fresh = next(r for r in a.get(f"/admin/exams/{exam}/monitor").json()["candidates"]
                 if r["email"] == email)
    check("freshly started, the candidate is not yet idle", fresh["idle_seconds"] < 60, True)
    cand_name = fresh["name"]

    age_out(att, minutes=11)
    aged = next(r for r in a.get(f"/admin/exams/{exam}/monitor").json()["candidates"]
                if r["email"] == email)
    check("after the backdate the server reports a long idle", aged["idle_seconds"] >= 600, True)

    d = drv.browser(1400, 950)
    try:
        section("the live monitor surfaces the quiet candidate")
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        d.get(f"{drv.BASE}/admin/exams/{exam}/monitor")
        drv.wait_text(d, "Needs attention", timeout=25)
        drv.wait_text(d, "no activity for", timeout=15)
        body = d.find_element(By.TAG_NAME, "body").text

        check("it says they have gone quiet, with how long", "no activity for 11 min" in body, True)
        check("and names the candidate", cand_name in body, True)
        # It is a nudge, not an accusation: no violations, so not flagged.
        check("the candidate is not flagged", aged["flagged"], False)
        drv.shot(d, "admin-monitor-idle")
    finally:
        d.quit(); cand.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
