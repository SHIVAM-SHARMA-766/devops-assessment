#!/usr/bin/env python3
import sys, time
from datetime import datetime, timedelta, timezone
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def main():
    """Public registration, issued credentials, instructions gate"""
    a = admin()
    ids = fx.make_questions(a)
    exam_id = fx.make_exam(a, [ids["mcq"], ids["short"]])
    fx.publish(a, exam_id)
    # Unique per run: codes must be unique across exams with registration open,
    # and a fixed literal would collide with an earlier run's exam.
    code = fx.unique("HIRE").upper()
    a.post(f"/admin/exams/{exam_id}/registration?open=true&code={code}")

    anon = Api()
    email = f"{fx.unique('walkin')}@example.com"

    section("registering needs no account")
    bad = anon.post("/public/register", json={
        "full_name": "Wrong Code", "email": f"{fx.unique('x')}@example.com",
        "exam_code": "NOT-A-CODE"})
    check("a wrong exam code is refused", bad.status_code, 404)
    check("it does not say why", "not valid" in bad.json()["detail"], True)

    r = anon.post("/public/register", json={
        "full_name": "Walk In", "email": email, "phone": "9990001111",
        "exam_code": code})
    check("the right code registers with no login", r.status_code, 201)
    body = r.json()
    check("a candidate id is issued", body["candidate_id"].startswith("CAND-"), True)
    check("a password is issued", len(body["password"]) >= 8, True)
    check("it is flagged as a new account", body["new_account"], True)

    section("the exam details come back")
    exam = body["exam"]
    check("the exam is named", exam["id"], exam_id)
    check("with its duration", exam["duration_minutes"], 90)
    check("and how many questions", exam["question_count"], 2)
    check("and the pass mark", exam["passing_percent"], 50.0)

    section("the issued credentials work")
    cand = Api()
    check("login by candidate id", cand.login(body["candidate_id"], body["password"]).status_code, 200)
    check("the session knows who they are",
          cand.get("/auth/me").json()["candidate_id"], body["candidate_id"])
    by_email = Api()
    check("login by email works too", by_email.login(email, body["password"]).status_code, 200)
    check("a wrong password still fails",
          Api().login(body["candidate_id"], "nope-nope-nope").status_code, 401)

    section("they are already enrolled")
    mine = cand.get("/candidate/exams").json()
    check("the exam is on their dashboard", len(mine), 1)
    check("and it is the one they registered for", mine[0]["id"], exam_id)

    section("registering twice")
    again = anon.post("/public/register", json={
        "full_name": "Walk In", "email": email, "exam_code": code})
    check("the same person cannot register twice", again.status_code, 409)
    check("they are told to sign in", "already registered" in again.json()["detail"], True)

    second = fx.make_exam(a, [ids["mcq"]])
    fx.publish(a, second)
    code2 = fx.unique("SECOND").upper()
    a.post(f"/admin/exams/{second}/registration?open=true&code={code2}")
    r2 = anon.post("/public/register", json={
        "full_name": "Walk In", "email": email, "exam_code": code2})
    check("an existing candidate can join another exam", r2.status_code, 201)
    check("without a new account", r2.json()["new_account"], False)
    check("and without a reissued password", r2.json()["password"], None)
    check("they now have two exams", len(cand.get("/candidate/exams").json()), 2)

    section("instructions must be acknowledged")
    info = cand.get(f"/candidate/exams/{exam_id}/instructions").json()
    check("the instructions name the exam", info["exam"]["id"], exam_id)
    check("they greet the candidate by id", info["candidate"]["candidate_id"], body["candidate_id"])
    check("nothing is acknowledged yet", info["acknowledged"], False)
    check("the rules mention the flag threshold", info["exam"]["violation_flag_at"] >= 1, True)

    blocked = cand.post(f"/candidate/exams/{exam_id}/start")
    check("starting without acknowledging is refused", blocked.status_code, 403)
    check("and says why", "instructions" in blocked.json()["detail"], True)

    ack = cand.post(f"/candidate/exams/{exam_id}/acknowledge")
    check("the candidate can acknowledge", ack.json()["acknowledged"], True)
    check("it is remembered",
          cand.get(f"/candidate/exams/{exam_id}/instructions").json()["acknowledged"], True)
    started = cand.post(f"/candidate/exams/{exam_id}/start")
    check("then the exam starts", started.status_code, 200)

    section("a scheduled exam counts down instead of opening")
    soon = datetime.now(timezone.utc) + timedelta(minutes=30)
    later = soon + timedelta(hours=2)
    scheduled = fx.make_exam(a, [ids["mcq"]],
                             starts_at=soon.isoformat().replace("+00:00", "Z"),
                             ends_at=later.isoformat().replace("+00:00", "Z"))
    fx.publish(a, scheduled)
    code3 = fx.unique("LATER").upper()
    a.post(f"/admin/exams/{scheduled}/registration?open=true&code={code3}")
    waiter_email = f"{fx.unique('waiter')}@example.com"
    w = anon.post("/public/register", json={
        "full_name": "Early Bird", "email": waiter_email, "exam_code": code3}).json()
    waiter = Api()
    waiter.login(w["candidate_id"], w["password"])
    waiter.post(f"/candidate/exams/{scheduled}/acknowledge")

    info = waiter.get(f"/candidate/exams/{scheduled}/instructions").json()
    check("it cannot be started yet", info["can_start"], False)
    check("the reason is the schedule", "not started" in info["blocked_reason"], True)
    check("a countdown is provided", 1500 < info["seconds_until_start"] <= 1800, True)
    check("the server timestamps its own clock", "server_time" in info, True)
    check("starting early is refused",
          waiter.post(f"/candidate/exams/{scheduled}/start").status_code, 403)

    section("two open exams cannot share a code")
    third_exam = fx.make_exam(a, [ids["mcq"]])
    fx.publish(a, third_exam)
    clash = a.post(f"/admin/exams/{third_exam}/registration?open=true&code={code2}")
    check("a duplicate code is refused", clash.status_code, 409)
    check("and names the exam already using it", "already uses that code" in clash.text, True)

    section("registration can be closed again")
    a.post(f"/admin/exams/{exam_id}/registration?open=false")
    late = anon.post("/public/register", json={
        "full_name": "Too Late", "email": f"{fx.unique('late')}@example.com",
        "exam_code": code})
    check("a closed exam refuses new registrations", late.status_code, 404)

    section("the admin sees who registered")
    enrolments = a.get(f"/admin/exams/{exam_id}/enrolments").json()
    check("the walk-in appears", any(c["email"] == email for c in enrolments["candidates"]), True)
    actions = {e["action"] for e in a.get("/admin/audit").json()}
    check("public registration is audited", "public.register" in actions, True)

    for c in (a, anon, cand, by_email, waiter):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
