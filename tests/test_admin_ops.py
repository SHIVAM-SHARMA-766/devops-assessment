#!/usr/bin/env python3
import csv, io, sys, time
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def main():
    """Admin monitoring, manual re-evaluation, results and export"""
    a = admin()
    ids = fx.make_questions(a)
    exam_id = fx.make_exam(a, [ids["mcq"], ids["msq"], ids["short"]], passing_percent=60.0)

    c1, u1, e1 = fx.make_candidate(a, exam_id)
    c2, u2, e2 = fx.make_candidate(a, exam_id)
    c3, u3, e3 = fx.make_candidate(a, exam_id)
    fx.publish(a, exam_id)

    section("live monitoring")
    m = a.get(f"/admin/exams/{exam_id}/monitor").json()
    check("every assigned candidate appears", m["summary"]["assigned"], 3)
    check("nobody has started yet", m["summary"]["not_started"], 3)

    att1 = fx.start(c1, exam_id)
    att2 = fx.start(c2, exam_id)
    c1.put(f"/candidate/attempts/{att1}/answers/{ids['mcq']}",
           json={"payload": {"option_id": ids["mcq_options"]["pwd"]}})

    m = a.get(f"/admin/exams/{exam_id}/monitor").json()
    check("started candidates show as in progress", m["summary"]["in_progress"], 2)
    check("one candidate has still not started", m["summary"]["not_started"], 1)
    row = next(r for r in m["candidates"] if r["email"] == e1)
    check("progress is tracked", row["answered"], 1)
    check("progress percentage is computed", row["progress"], 33)
    check("time remaining is reported", row["remaining_seconds"] > 0, True)

    c2.post(f"/candidate/attempts/{att2}/events", json={"type": "TAB_SWITCH"})
    c2.post(f"/candidate/attempts/{att2}/events", json={"type": "TAB_SWITCH"})
    c2.post(f"/candidate/attempts/{att2}/events", json={"type": "FULLSCREEN_EXIT"})
    m = a.get(f"/admin/exams/{exam_id}/monitor").json()
    check("flagged candidates are surfaced", m["summary"]["flagged"], 1)
    row2 = next(r for r in m["candidates"] if r["email"] == e2)
    check("violation count is visible to the invigilator", row2["violations"], 3)

    section("submission review")
    c1.put(f"/candidate/attempts/{att1}/answers/{ids['short']}",
           json={"payload": {"text": "git chekout -b"}})  # a typo: auto-marked wrong
    c1.post(f"/candidate/attempts/{att1}/submit")

    detail = a.get(f"/admin/attempts/{att1}").json()
    check("admin sees every answer", len(detail["answers"]), 3)
    check("admin sees the recorded events", isinstance(detail["events"], list), True)
    short_row = next(r for r in detail["answers"] if r["question_id"] == ids["short"])
    check("admin sees what the candidate wrote", short_row["given"], "git chekout -b")
    check("admin sees the expected answer", "git checkout -b" in short_row["expected"], True)
    check("the typo was auto-marked wrong", short_row["auto_score"], 0.0)

    mcq_row = next(r for r in detail["answers"] if r["question_id"] == ids["mcq"])
    check("a correct answer is auto-scored", mcq_row["auto_score"], 2.0)

    section("manual re-evaluation")
    before = a.get(f"/admin/attempts/{att1}").json()["attempt"]["final_score"]
    r = a.post(f"/admin/answers/{short_row['answer_id']}/review",
               json={"updated_score": 2.0, "comment": "Typo only; the candidate clearly knew it."})
    check("admin can override a score", r.status_code, 200)
    check("the answer score changes", r.json()["final_score"], 2.0)
    check("the attempt total is recalculated", r.json()["attempt_score"], before + 2.0)

    over = a.post(f"/admin/answers/{short_row['answer_id']}/review",
                  json={"updated_score": 99.0, "comment": "too generous"})
    check("a score above the question maximum is refused", over.status_code, 422)

    detail = a.get(f"/admin/attempts/{att1}").json()
    reviewed = next(r for r in detail["answers"] if r["question_id"] == ids["short"])
    check("the override is recorded", len(reviewed["reviews"]), 1)
    check("the audit trail keeps the original score", reviewed["reviews"][0]["original_score"], 0.0)
    check("the audit trail keeps the new score", reviewed["reviews"][0]["updated_score"], 2.0)
    check("the audit trail keeps the reason",
          "Typo" in reviewed["reviews"][0]["comment"], True)
    check("the audit trail names the reviewer",
          reviewed["reviews"][0]["reviewer"] is not None, True)
    check("the automatic score is preserved alongside the override",
          reviewed["auto_score"], 0.0)

    section("results")
    res = a.get(f"/admin/exams/{exam_id}/results").json()
    check("submitted attempts appear in results", len(res["results"]), 1)
    row = res["results"][0]
    check("results show the final score", row["score"], 4.0)
    check("results show the automatic score separately", row["auto_score"], 2.0)
    check("results record that a human reviewed it", row["manually_reviewed"], True)
    check("results include time taken", row["time_taken_minutes"] is not None, True)

    filtered = a.get(f"/admin/exams/{exam_id}/results", params={"passed": "false"}).json()
    check("results can be filtered by outcome", len(filtered["results"]), 1)
    high = a.get(f"/admin/exams/{exam_id}/results", params={"min_percent": 90}).json()
    check("results can be filtered by percentage", len(high["results"]), 0)

    section("export")
    csv_resp = a.get(f"/admin/exams/{exam_id}/results.csv")
    check("CSV export works", csv_resp.status_code, 200)
    check("CSV is served as a download",
          "attachment" in csv_resp.headers.get("content-disposition", ""), True)
    check("CSV has a header row",
          csv_resp.text.splitlines()[0].startswith("candidate_id,name,email,phone"), True)
    check("CSV contains the candidate", e1 in csv_resp.text, True)

    section("the CSV counts who did not sit it")
    # Someone registered who never started is the row a hiring team most wants,
    # and the export used to leave them out entirely because it listed attempts.
    ghost, ghost_uid, ghost_email = fx.make_candidate(a, exam_id)
    ghost.close()
    rows = list(csv.DictReader(io.StringIO(
        a.get(f"/admin/exams/{exam_id}/results.csv").text)))
    absent = next((r for r in rows if r["email"] == ghost_email), None)
    check("a registered candidate who never started is still a row", bool(absent), True)
    check("and is named as not attempted", absent["status"], "Not attempted")
    check("with no score rather than a zero", absent["score"], "")
    check("and no pass or fail", absent["result"], "")

    sat = next(r for r in rows if r["email"] == e1)
    check("someone who sat it keeps their score", float(sat["score"]) > 0, True)
    check("and is marked submitted", sat["status"], "Submitted")
    check("with a pass or a fail", sat["result"] in ("Pass", "Fail"), True)

    section("the CSV says whose score is still waiting on a human")
    # The column has to mean what its header says: a candidate with a free-text
    # answer nobody has marked yet is *awaiting review*, so their Pass/Fail is
    # provisional. It is the opposite of having *already* been reviewed — and it
    # used to report that opposite, pointing a marker at the rows already done.
    cp, cp_uid, cp_email = fx.make_candidate(a, exam_id)
    patt = fx.start(cp, exam_id)
    cp.put(f"/candidate/attempts/{patt}/answers/{ids['short']}",
           json={"payload": {"text": "git chekout -b"}})  # a typo: auto-marked wrong, unreviewed
    cp.post(f"/candidate/attempts/{patt}/submit")

    rows = list(csv.DictReader(io.StringIO(
        a.get(f"/admin/exams/{exam_id}/results.csv").text)))
    pending = next(r for r in rows if r["email"] == cp_email)
    check("an unmarked free-text answer leaves the row awaiting review",
          pending["awaiting_review"], "Yes")
    reviewed = next(r for r in rows if r["email"] == e1)
    check("a row whose free-text answer was already marked is not awaiting review",
          reviewed["awaiting_review"], "No")
    check("but it is still recorded as manually reviewed in the results",
          next(r for r in a.get(f"/admin/exams/{exam_id}/results").json()["results"]
               if r["email"] == e1)["manually_reviewed"], True)

    section("an invigilator can give someone their exam back")
    # Laptops die, wifi drops, and a violation policy sometimes closes an
    # attempt it should not have. Until these existed the only admin actions on
    # an attempt were reading it, overriding a score and exporting it.
    rescue_exam = fx.make_exam(a, [ids["mcq"], ids["short"]], duration_minutes=30,
                               violation_flag_at=2, violation_autosubmit_at=2)
    rc, ruid, _ = fx.make_candidate(a, rescue_exam)
    fx.publish(a, rescue_exam)
    ratt = fx.start(rc, rescue_exam)

    had = rc.get(f"/candidate/attempts/{ratt}/time").json()["remaining_seconds"]
    r = a.post(f"/admin/attempts/{ratt}/extend",
               params={"minutes": 15, "reason": "laptop restarted"})
    check("extending an attempt works", r.status_code, 200)
    now_left = rc.get(f"/candidate/attempts/{ratt}/time").json()["remaining_seconds"]
    check("the time is added to what was left", 870 <= now_left - had <= 900, True)
    check("reinstating a live attempt is refused",
          a.post(f"/admin/attempts/{ratt}/reinstate", params={"minutes": 10}).status_code, 409)

    # Answer something, then get terminated by the policy.
    rc.put(f"/candidate/attempts/{ratt}/answers/{ids['mcq']}",
           json={"payload": {"option_id": ids["mcq_options"]["pwd"]}})
    for _ in range(2):
        rc.post(f"/candidate/attempts/{ratt}/events", json={"type": "TAB_SWITCH", "payload": {}})
        time.sleep(1.0)
    closed = a.get(f"/admin/attempts/{ratt}").json()["attempt"]
    check("the policy closed the attempt", closed["status"], "terminated")
    scored = closed["final_score"]
    check("and the candidate cannot carry on",
          rc.put(f"/candidate/attempts/{ratt}/answers/{ids['short']}",
                 json={"payload": {"text": "git push"}}).status_code, 409)

    r = a.post(f"/admin/attempts/{ratt}/reinstate",
               params={"minutes": 20, "reason": "wifi dropped, not their doing"})
    check("reinstating works", r.status_code, 200)
    check("it says what it reopened", r.json()["was"], "terminated")
    check("the candidate can answer again",
          rc.put(f"/candidate/attempts/{ratt}/answers/{ids['short']}",
                 json={"payload": {"text": "git push"}}).status_code, 200)

    back = a.get(f"/admin/attempts/{ratt}").json()
    check("their violation count is cleared", back["attempt"]["violation_count"], 0)
    check("the flag stays, as a note for whoever reviews it", back["attempt"]["flagged"], True)
    check("and the work they had done is still there", back["attempt"]["final_score"] >= scored, True)

    # Without clearing the count, the next violation would close it instantly.
    rc.post(f"/candidate/attempts/{ratt}/events", json={"type": "TAB_SWITCH", "payload": {}})
    check("one more violation does not close it again at once",
          a.get(f"/admin/attempts/{ratt}").json()["attempt"]["status"], "in_progress")

    kinds = [e["type"] for e in a.get(f"/admin/attempts/{ratt}").json()["events"]]
    check("the extension is on the attempt's timeline", "TIME_EXTENDED" in kinds, True)
    check("so is the reinstatement", "REINSTATED" in kinds, True)
    actions = {x["action"] for x in a.get("/admin/audit").json()}
    check("both are audited", {"attempt.extend", "attempt.reinstate"} <= actions, True)
    check("a candidate cannot do it to themselves",
          rc.post(f"/admin/attempts/{ratt}/extend", params={"minutes": 10}).status_code, 403)
    rc.close()

    section("audit log")
    log = a.get("/admin/audit").json()
    actions = {entry["action"] for entry in log}
    check("question creation is audited", "question.create" in actions, True)
    check("exam creation is audited", "exam.create" in actions, True)
    check("score overrides are audited", "answer.review" in actions, True)
    check("submissions are audited", "attempt.submit" in actions, True)
    check("logins are audited", "auth.login" in actions, True)
    # The log's whole job is to say who. An admin action must name the person,
    # not leave a reader to look up an integer id.
    admin_entry = next(e for e in log if e["action"] == "answer.review")
    check("an admin action names the actor", bool(admin_entry["actor_name"]), True)
    check("and carries their email", "@" in (admin_entry["actor_email"] or ""), True)
    check("the actor id is still there for a machine", admin_entry["actor_id"] is not None, True)

    section("results authorization")
    check("a candidate cannot read the monitor",
          c1.get(f"/admin/exams/{exam_id}/monitor").status_code, 403)
    check("a candidate cannot read another attempt's detail",
          c1.get(f"/admin/attempts/{att1}").status_code, 403)
    check("a candidate cannot override a score",
          c1.post(f"/admin/answers/{short_row['answer_id']}/review",
                  json={"updated_score": 2.0}).status_code, 403)
    check("a candidate cannot export results",
          c1.get(f"/admin/exams/{exam_id}/results.csv").status_code, 403)

    for c in (a, c1, c2, c3):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
