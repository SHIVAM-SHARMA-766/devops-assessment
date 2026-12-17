#!/usr/bin/env python3
"""Setting an exam's registration code keeps it usable, and closing keeps it.

The registration endpoint carries both the open/closed switch and the code, so
two mistakes were easy to make. Closing registration while a half-typed code
sat in the box rewrote the code as a side effect, and an emptied box cleared the
code entirely — which strands everyone who has it, since a candidate reaches the
exam by its code to register and again to sign in. A code was also stored
exactly as typed while sign-in compares it upper-cased, so a lower-case code
could never be matched.

Checks: a code is stored the way it is compared; leaving the code out of a call
does not touch it (closing preserves it); and an explicit empty code is refused.
"""
import os, sys, uuid
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from client import admin, Api
from runner import check, section, run
import fixtures as fx


def reg(a, exam, **params):
    return a.post(f"/admin/exams/{exam}/registration", params=params)


def main():
    """The registration code is normalised, preserved on close, and never emptied"""
    a = admin()
    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"]])
    fx.publish(a, exam)                             # live, so public registration can see it
    typed = f"regt-{uuid.uuid4().hex[:8]}"          # lower case on purpose

    section("a code is stored the one way it is compared")
    r = reg(a, exam, open=True, code=typed)
    check("setting the code succeeds", r.status_code, 200)
    stored = a.get(f"/admin/exams/{exam}").json()["registration_code"]
    check("it is stored upper-cased, as sign-in will look it up", stored, typed.upper())

    section("a candidate can actually register with the code as they'd type it")
    anon = Api()
    rr = anon.post("/public/register", json={
        "full_name": "Case Insensitive", "email": f"{fx.unique('case')}@example.com",
        "phone": "9876500000", "exam_code": typed, "password": "RegCodePass1"})
    check("the lower-case spelling of the code registers", rr.status_code, 201)
    anon.close()

    section("closing registration does not disturb the code")
    r = reg(a, exam, open=False)                    # no code param → leave it alone
    check("closing succeeds", r.status_code, 200)
    after = a.get(f"/admin/exams/{exam}").json()
    check("registration is closed", after["registration_open"], False)
    check("the code is unchanged", after["registration_code"], stored)

    section("the code cannot be emptied out from under the candidates")
    r = reg(a, exam, open=True, code="")
    check("an explicit empty code is refused", r.status_code, 422)
    check("and the code is still there", a.get(f"/admin/exams/{exam}").json()["registration_code"], stored)

    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
