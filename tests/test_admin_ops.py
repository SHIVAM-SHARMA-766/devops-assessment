#!/usr/bin/env python3
import sys, time
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def main():
    """Admin monitoring, manual re-evaluation, results and export"""
    a = admin()
    ids = fx.make_questions(a)
    exam_id = fx.make_exam(a, [ids["mcq"], ids["msq"], ids["short"]], passing_percent=60.0)

    c1, u1, e1 = fx.make_candidate(a)
    c2, u2, e2 = fx.make_candidate(a)
    c3, u3, e3 = fx.make_candidate(a)
    fx.assign(a, exam_id, [u1, u2, u3])
    fx.publish(a, exam_id)

    section("live monitoring")
    m = a.get(f"/admin/exams/{exam_id}/monitor").json()
    check("every assigned candidate appears", m["summary"]["assigned"], 3)
    check("nobody has started yet", m["summary"]["not_started"], 3)

    att1 = c1.post(f"/candidate/exams/{exam_id}/start").json()["attempt_id"]
    att2 = c2.post(f"/candidate/exams/{exam_id}/start").json()["attempt_id"]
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
    check("CSV has a header row", "candidate,email,status" in csv_resp.text, True)
    check("CSV contains the candidate", e1 in csv_resp.text, True)

    section("audit log")
    log = a.get("/admin/audit").json()
    actions = {entry["action"] for entry in log}
    check("question creation is audited", "question.create" in actions, True)
    check("exam creation is audited", "exam.create" in actions, True)
    check("score overrides are audited", "answer.review" in actions, True)
    check("submissions are audited", "attempt.submit" in actions, True)
    check("logins are audited", "auth.login" in actions, True)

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
