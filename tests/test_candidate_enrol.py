#!/usr/bin/env python3
"""A signed-in candidate can add another exam by its code.

The candidate dashboard offers "Have another exam code?" — the way a candidate
already sitting one exam joins a second. It posts to /candidate/enrol, which is
the authenticated counterpart to public registration: the code names the exam,
and a password is chosen for that exam alone, so two registrations stay
independent (the password set here signs the candidate in for THIS exam and not
for the one they are already on).

Checks: enrolling adds the exam and makes a usable, exam-specific password;
the two registrations' passwords do not cross; and the ways it can go wrong —
a bad or closed code, a second enrol, a weak password, a non-candidate — are
each refused.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from client import admin, Api
from runner import check, section, run
import fixtures as fx

B_PASSWORD = "ExamBpass123"


def main():
    """/candidate/enrol adds an exam with its own password, and refuses the bad cases"""
    a = admin()
    ids = fx.make_questions(a)
    exam_a = fx.make_exam(a, [ids["mcq"]])
    exam_b = fx.make_exam(a, [ids["mcq"]])

    # Registered for A the ordinary way; B is published with self-registration open.
    cand, _, email = fx.make_candidate(a, exam_a)
    fx.publish(a, exam_b)
    a.post(f"/admin/exams/{exam_b}/registration?open=true")
    code_b = fx.exam_code(a, exam_b)

    section("a wrong or closed code is refused, opaquely")
    check("a code that matches no exam is a 404",
          cand.post("/candidate/enrol", json={"code": "EX-ZZZZ-ZZZZ",
                                              "password": B_PASSWORD}).status_code, 404)
    draft = fx.make_exam(a, [ids["mcq"]])           # never published → registration shut
    check("a code whose registration is not open is the same 404",
          cand.post("/candidate/enrol",
                    json={"code": fx.exam_code(a, draft), "password": B_PASSWORD}).status_code, 404)

    section("a weak password is refused before anything is written")
    check("under eight characters is a 422",
          cand.post("/candidate/enrol", json={"code": code_b, "password": "short"}).status_code, 422)

    section("the right code enrols the candidate")
    r = cand.post("/candidate/enrol", json={"code": code_b, "password": B_PASSWORD})
    check("enrolling succeeds", r.status_code, 201)
    check("and names the exam joined", r.json()["exam_id"], exam_b)
    listed = {e["id"] for e in cand.get("/candidate/exams").json()}
    check("the new exam now appears on the candidate's list", exam_b in listed, True)

    section("the password is this exam's own")
    check("the candidate can sign in for the new exam with the chosen password",
          Api().login(email, B_PASSWORD, code_b).status_code, 200)
    check("but not with the password of the exam they were already on",
          Api().login(email, fx.CANDIDATE_PASSWORD, code_b).status_code, 401)
    check("and the original exam is untouched by the new password",
          Api().login(email, fx.CANDIDATE_PASSWORD, fx.exam_code(a, exam_a)).status_code, 200)

    section("it refuses to add the same exam twice")
    check("a second enrol for the same exam is a 409",
          cand.post("/candidate/enrol", json={"code": code_b, "password": B_PASSWORD}).status_code, 409)

    section("only a candidate can enrol")
    check("an admin session is refused",
          a.post("/candidate/enrol", json={"code": code_b, "password": B_PASSWORD}).status_code, 403)

    cand.close(); a.close()


if __name__ == "__main__":
    sys.exit(run(main))
