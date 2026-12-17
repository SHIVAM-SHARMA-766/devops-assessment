#!/usr/bin/env python3
"""The spreadsheet's candidate summary shows the retake, not the first try.

When an exam allows more than one attempt, the later attempt replaces the
earlier one — the CSV export already treats "the latest attempt is the result".
The xlsx Candidates sheet, though, read `attempts[0]`, the *first* attempt, off
a query with no ordering at all. So a candidate who scored 0 on a first try and
then passed on a retake showed up on the summary sheet as a 0 — fail — while the
CSV of the same exam showed them passing. This checks the summary now reads the
latest attempt, and that the Answers sheet still carries every attempt.
"""
import io, sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import admin
from runner import check, section, run
import fixtures as fx


def main():
    """The xlsx summary row reflects a candidate's latest attempt"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"]], max_attempts=2, passing_percent=50.0,
                        negative_marking=False)
    cand, _, email = fx.make_candidate(a, exam)
    fx.publish(a, exam)

    section("a candidate fails a first attempt, then retakes and passes")
    att1 = fx.start(cand, exam)
    cand.put(f"/candidate/attempts/{att1}/answers/{ids['mcq']}",
             json={"payload": {"option_id": ids["mcq_options"]["ls"]}})   # wrong -> 0
    cand.post(f"/candidate/attempts/{att1}/submit")
    first = a.get(f"/admin/attempts/{att1}").json()["attempt"]
    check("the first attempt scored zero", first["final_score"], 0.0)

    att2 = fx.start(cand, exam)
    check("a second attempt is a new attempt", att2 != att1, True)
    cand.put(f"/candidate/attempts/{att2}/answers/{ids['mcq']}",
             json={"payload": {"option_id": ids["mcq_options"]["pwd"]}})  # right -> 2
    cand.post(f"/candidate/attempts/{att2}/submit")
    second = a.get(f"/admin/attempts/{att2}").json()["attempt"]
    check("the retake scored full marks", second["final_score"], 2.0)

    section("the spreadsheet summary shows the retake, not the first try")
    from openpyxl import load_workbook
    resp = a.get(f"/admin/exams/{exam}/export.xlsx")
    check("the export works", resp.status_code, 200)
    wb = load_workbook(io.BytesIO(resp.content))
    head = [c.value for c in wb["Candidates"][1]]
    rows = [r for r in wb["Candidates"].iter_rows(min_row=2, values_only=True)
            if r[head.index("Email")] == email]
    check("the candidate is one summary row, not one per attempt", len(rows), 1)
    row = rows[0]
    check("the summary score is the retake's, not the first try's",
          float(row[head.index("Score")]), 2.0)
    check("and the result reads pass, not the first try's fail",
          row[head.index("Result")], "Pass")
    check("and the status is the latest attempt's", row[head.index("Status")], "submitted")

    section("the answers sheet still carries every attempt")
    ans = [r for r in wb["Answers"].iter_rows(min_row=2, values_only=True)]
    # Both attempts answered the one MCQ, so this candidate has two answer rows.
    mine = [r for r in ans if r[1] == "Flow Candidate"]
    check("every attempt's answer is in the full record", len(mine), 2)
    check("one of them is the wrong first answer",
          any(r[head_ans(wb).index("Final score")] == 0.0 for r in mine), True)
    check("and one is the right retake answer",
          any(r[head_ans(wb).index("Final score")] == 2.0 for r in mine), True)

    cand.close(); a.close()


def head_ans(wb):
    return [c.value for c in wb["Answers"][1]]


if __name__ == "__main__":
    sys.exit(run(main))
