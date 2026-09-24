#!/usr/bin/env python3
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def main():
    """Exam-scoped self-registration"""
    a = admin()
    ids = fx.make_questions(a)
    exam_id = fx.make_exam(a, [ids["mcq"], ids["short"]])
    cand, uid, email = fx.make_candidate(a)

    section("registration is closed by default")
    check("a new exam has registration closed",
          a.get(f"/admin/exams/{exam_id}").json()["registration_open"], False)
    check("closed exams are not listed to candidates",
          any(e["id"] == exam_id for e in cand.get("/candidate/open-exams").json()), False)
    check("enrolling into a closed exam is refused",
          cand.post(f"/candidate/exams/{exam_id}/enrol", json={}).status_code, 403)

    section("an empty exam cannot open registration")
    empty = a.post("/admin/exams", json={"title": "Empty", "duration_minutes": 30}).json()["id"]
    check("opening registration on an empty exam is refused",
          a.post(f"/admin/exams/{empty}/registration?open=true").status_code, 422)

    section("opening registration with a code")
    fx.publish(a, exam_id)
    # Unique per run: an open exam's code must not collide with another's.
    code = fx.unique("DEVOPS").upper()
    r = a.post(f"/admin/exams/{exam_id}/registration?open=true&code={code}")
    check("admin can open registration", r.status_code, 200)
    check("the code is stored", r.json()["registration_code"], code)

    listing = cand.get("/candidate/open-exams").json()
    row = next((e for e in listing if e["id"] == exam_id), None)
    check("the exam is now listed to candidates", row is not None, True)
    check("the listing says a code is needed", row["requires_code"], True)
    check("the listing shows how many questions", row["question_count"], 2)
    check("the listing shows the total marks", row["total_marks"], 4.0)
    check("the code itself is never sent to candidates", "registration_code" in row, False)

    section("the code is enforced")
    check("a wrong code is rejected",
          cand.post(f"/candidate/exams/{exam_id}/enrol", json={"code": "WRONG"}).status_code, 403)
    check("a missing code is rejected",
          cand.post(f"/candidate/exams/{exam_id}/enrol", json={}).status_code, 403)
    check("candidate is still not enrolled after failed attempts",
          len(cand.get("/candidate/exams").json()), 0)

    r = cand.post(f"/candidate/exams/{exam_id}/enrol", json={"code": code.lower()})
    check("the code is accepted case-insensitively", r.status_code, 200)
    check("the candidate is enrolled", r.json()["enrolled"], True)

    section("after enrolling")
    mine = cand.get("/candidate/exams").json()
    check("the exam appears in my exams", len(mine), 1)
    check("and it is startable", mine[0]["can_start"], True)
    check("it disappears from the open list",
          any(e["id"] == exam_id for e in cand.get("/candidate/open-exams").json()), False)
    r = cand.post(f"/candidate/exams/{exam_id}/enrol", json={"code": code})
    check("enrolling twice is harmless", r.json()["already"], True)

    check("the admin sees the enrolment",
          a.get(f"/admin/exams/{exam_id}/enrolments").json()["count"], 1)
    check("the enrolment names the candidate",
          a.get(f"/admin/exams/{exam_id}/enrolments").json()["candidates"][0]["email"], email)

    section("an exam with no code")
    open_exam = fx.make_exam(a, [ids["mcq"]])
    fx.publish(a, open_exam)
    a.post(f"/admin/exams/{open_exam}/registration?open=true&code=")
    other, _, _ = fx.make_candidate(a)
    row = next(e for e in other.get("/candidate/open-exams").json() if e["id"] == open_exam)
    check("no code is advertised when none is set", row["requires_code"], False)
    check("anyone can enrol when no code is set",
          other.post(f"/candidate/exams/{open_exam}/enrol", json={}).status_code, 200)

    section("closing registration again")
    a.post(f"/admin/exams/{exam_id}/registration?open=false")
    third, _, _ = fx.make_candidate(a)
    check("a closed exam vanishes from the open list",
          any(e["id"] == exam_id for e in third.get("/candidate/open-exams").json()), False)
    check("and cannot be joined",
          third.post(f"/candidate/exams/{exam_id}/enrol", json={"code": code}).status_code, 403)
    check("already-enrolled candidates keep their place",
          len(cand.get("/candidate/exams").json()), 1)

    section("authorization")
    check("a candidate cannot open registration",
          cand.post(f"/admin/exams/{exam_id}/registration?open=true").status_code, 403)
    check("a candidate cannot read the enrolment list",
          cand.get(f"/admin/exams/{exam_id}/enrolments").status_code, 403)

    section("hints")
    hint_q = a.post("/admin/questions", json={
        "code": fx.unique("hint"), "type": "short", "module": "Linux",
        "title": "With a hint", "body_md": "Which command lists files?",
        "marks": 2, "accepted_answers": ["ls"], "hint": "Two letters, starts with l.",
    }).json()["id"]
    hint_exam = fx.make_exam(a, [hint_q])
    hc, huid, _ = fx.make_candidate(a)
    fx.assign(a, hint_exam, [huid]); fx.publish(a, hint_exam)
    att = fx.start(hc, hint_exam)

    paper = hc.get(f"/candidate/attempts/{att}").json()["questions"][0]
    check("the paper says a hint exists", paper["has_hint"], True)
    check("the hint text is not in the paper", "Two letters" in str(paper), False)
    r = hc.post(f"/candidate/attempts/{att}/hint/{hint_q}")
    check("the hint can be fetched on demand", r.json()["hint"], "Two letters, starts with l.")

    detail = a.get(f"/admin/attempts/{att}").json()
    check("viewing a hint is recorded",
          any(e["type"] == "HINT_VIEWED" for e in detail["events"]), True)

    for c in (a, cand, other, third, hc):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
