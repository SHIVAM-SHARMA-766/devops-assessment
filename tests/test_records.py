#!/usr/bin/env python3
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def main():
    """Deleting exam records, and the levels questions are graded at"""
    a = admin()
    ids = fx.make_questions(a)

    section("question levels")
    q = a.post("/admin/questions", json={
        "code": fx.unique("lvl"), "type": "short", "title": "A basic question",
        "marks": 2, "accepted_answers": ["x"], "difficulty": "basic", "tags": ["linux"]})
    check("basic is a level", q.status_code, 201)
    check("it is stored", q.json()["difficulty"], "basic")
    for level in ("medium", "advanced"):
        r = a.post("/admin/questions", json={
            "code": fx.unique(level), "type": "short", "title": f"An {level} question",
            "marks": 2, "accepted_answers": ["x"], "difficulty": level})
        check(f"{level} is a level", r.status_code, 201)
    old = a.post("/admin/questions", json={
        "code": fx.unique("old"), "type": "short", "title": "Old level",
        "marks": 2, "accepted_answers": ["x"], "difficulty": "easy"})
    check("the retired 'easy' level is refused", old.status_code, 422)

    section("deletion impact is shown before asking")
    exam_id = fx.make_exam(a, [ids["mcq"], ids["short"]])
    fx.publish(a, exam_id)
    c1, u1, e1 = fx.make_candidate(a, exam_id)
    c2, u2, e2 = fx.make_candidate(a, exam_id)
    att1 = fx.start(c1, exam_id)
    c1.put(f"/candidate/attempts/{att1}/answers/{ids['short']}",
           json={"payload": {"text": "an answer"}})
    c1.post(f"/candidate/attempts/{att1}/submit")

    impact = a.get(f"/admin/exams/{exam_id}/deletion-impact").json()
    check("it counts the registrations", impact["registrations"], 2)
    check("and the attempts", impact["attempts"], 1)
    check("and how many were submitted", impact["submitted"], 1)
    check("and says the bank is kept", impact["questions_kept"], 2)

    section("an exam in progress cannot be deleted out from under people")
    att2 = fx.start(c2, exam_id)
    blocked = a.delete(f"/admin/exams/{exam_id}")
    check("deleting is refused while someone is sitting it", blocked.status_code, 409)
    check("and says how many", "1 candidate" in blocked.json()["detail"], True)
    c2.post(f"/candidate/attempts/{att2}/submit")

    section("removing one candidate's record")
    before = a.get(f"/admin/exams/{exam_id}/overview").json()
    check("both candidates are on the exam", before["summary"]["registered"], 2)
    r = a.delete(f"/admin/exams/{exam_id}/candidates/{u1}/record")
    check("the record is removed", r.status_code, 204)
    after = a.get(f"/admin/exams/{exam_id}/overview").json()
    check("one candidate is left", after["summary"]["registered"], 1)
    check("and it is the other one", after["candidates"][0]["email"], e2)
    check("their attempt is gone too",
          a.get(f"/admin/attempts/{att1}").status_code, 404)
    check("but the account survives",
          len(a.get(f"/admin/candidates?search={e1}").json()), 1)
    check("removing a record that is not there is a 404",
          a.delete(f"/admin/exams/{exam_id}/candidates/{u1}/record").status_code, 404)
    check("so they can register for it again",
          a.post(f"/admin/exams/{exam_id}/candidates", json=[u1]).status_code, 201)

    section("deleting the exam")
    r = a.delete(f"/admin/exams/{exam_id}")
    check("a finished exam can be deleted", r.status_code, 204)
    check("it is gone", a.get(f"/admin/exams/{exam_id}").status_code, 404)
    check("the questions stay in the bank",
          a.get(f"/admin/questions/{ids['mcq']}").status_code, 200)
    check("the candidates keep their accounts",
          len(a.get(f"/admin/candidates?search={e2}").json()), 1)
    actions = {e["action"] for e in a.get("/admin/audit").json()}
    check("deleting an exam is audited", "exam.delete" in actions, True)
    check("removing a candidate record is audited",
          "exam.delete_candidate_record" in actions, True)

    section("authorization")
    other_exam = fx.make_exam(a, [ids["mcq"]])
    fx.publish(a, other_exam)
    cand, uid, _ = fx.make_candidate(a, other_exam)
    check("a candidate cannot see the deletion impact",
          cand.get(f"/admin/exams/{other_exam}/deletion-impact").status_code, 403)
    check("a candidate cannot delete an exam",
          cand.delete(f"/admin/exams/{other_exam}").status_code, 403)
    check("a candidate cannot delete a record",
          cand.delete(f"/admin/exams/{other_exam}/candidates/{uid}/record").status_code, 403)

    for c in (a, c1, c2, cand):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
