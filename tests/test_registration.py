#!/usr/bin/env python3
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def main():
    """Admin registration controls, codes and hints"""
    a = admin()
    ids = fx.make_questions(a)
    exam_id = fx.make_exam(a, [ids["mcq"], ids["short"]])

    section("every exam gets a unique code when it is created")
    code = a.get(f"/admin/exams/{exam_id}").json()["registration_code"]
    check("a code is allocated automatically", bool(code), True)
    check("it is readable", code.startswith("EX-"), True)
    other_exam = fx.make_exam(a, [ids["mcq"]])
    other_code = a.get(f"/admin/exams/{other_exam}").json()["registration_code"]
    check("two exams never share a code", code == other_code, False)

    clash = a.post("/admin/exams", json={"title": "Clashing exam",
                                         "duration_minutes": 30,
                                         "registration_code": code})
    check("a code already in use is refused on create", clash.status_code, 409)
    clash2 = a.post(f"/admin/exams/{other_exam}/registration?open=true&code={code}")
    check("and refused when setting it later", clash2.status_code, 409)

    section("registration is closed by default")
    check("a new exam has registration closed",
          a.get(f"/admin/exams/{exam_id}").json()["registration_open"], False)
    anon = Api()
    check("a closed exam refuses public registration",
          anon.post("/public/register", json={
              "full_name": "Too Early", "phone": "9876500000", "email": f"{fx.unique('early')}@example.com",
              "exam_code": code, "password": "CandPass12345"}).status_code, 404)

    section("an empty exam cannot open registration")
    empty = a.post("/admin/exams", json={"title": "Empty", "duration_minutes": 30}).json()["id"]
    check("opening registration on an empty exam is refused",
          a.post(f"/admin/exams/{empty}/registration?open=true").status_code, 422)

    section("opening it")
    fx.publish(a, exam_id)
    r = a.post(f"/admin/exams/{exam_id}/registration?open=true")
    check("admin can open registration", r.status_code, 200)
    check("the code is unchanged", r.json()["registration_code"], code)

    reg = anon.post("/public/register", json={
        "full_name": "Walk In", "phone": "9876500000", "email": f"{fx.unique('walk')}@example.com",
        "exam_code": code, "password": "CandPass12345"})
    check("now the public form accepts it", reg.status_code, 201)

    section("the admin overview shows who registered")
    overview = a.get(f"/admin/exams/{exam_id}/overview").json()
    check("the code is on the exam page", overview["exam"]["registration_code"], code)
    check("registration state is shown", overview["exam"]["registration_open"], True)
    check("the registered count is right", overview["summary"]["registered"], 1)
    check("nobody has started yet", overview["summary"]["not_started"], 1)
    check("candidate details are listed",
          overview["candidates"][0]["name"], "Walk In")
    check("with their candidate id",
          overview["candidates"][0]["candidate_id"].startswith("CAND-"), True)
    check("and whether they accepted the rules",
          overview["candidates"][0]["acknowledged"], False)

    section("closing it again")
    a.post(f"/admin/exams/{exam_id}/registration?open=false")
    check("a closed exam refuses new registrations",
          anon.post("/public/register", json={
              "full_name": "Too Late", "phone": "9876500000", "email": f"{fx.unique('late')}@example.com",
              "exam_code": code, "password": "CandPass12345"}).status_code, 404)

    section("authorization")
    cand, uid, email = fx.make_candidate(a, exam_id)
    check("a candidate cannot open registration",
          cand.post(f"/admin/exams/{exam_id}/registration?open=true").status_code, 403)
    check("a candidate cannot read the overview",
          cand.get(f"/admin/exams/{exam_id}/overview").status_code, 403)

    section("hints")
    hint_q = a.post("/admin/questions", json={
        "code": fx.unique("hint"), "type": "short",         "title": "With a hint", "body_md": "Which command lists files?",
        "marks": 2, "accepted_answers": ["ls"], "hint": "Two letters, starts with l.",
    }).json()["id"]
    hint_exam = fx.make_exam(a, [hint_q])
    hc, huid, _ = fx.make_candidate(a, hint_exam)
    fx.publish(a, hint_exam)
    att = fx.start(hc, hint_exam)

    paper = hc.get(f"/candidate/attempts/{att}").json()["questions"][0]
    check("the paper says a hint exists", paper["has_hint"], True)
    check("the hint text is not in the paper", "Two letters" in str(paper), False)
    r = hc.post(f"/candidate/attempts/{att}/hint/{hint_q}")
    check("the hint can be fetched on demand", r.json()["hint"], "Two letters, starts with l.")
    detail = a.get(f"/admin/attempts/{att}").json()
    check("viewing a hint is recorded",
          any(e["type"] == "HINT_VIEWED" for e in detail["events"]), True)

    for c in (a, anon, cand, hc):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
