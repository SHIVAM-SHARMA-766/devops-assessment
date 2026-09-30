#!/usr/bin/env python3
import sys, time
from uuid import uuid4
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
    code = fx.exam_code(a, exam_id)
    a.post(f"/admin/exams/{exam_id}/registration?open=true")

    anon = Api()
    email = f"{fx.unique('walkin')}@example.com"

    section("registering needs no account")
    bad = anon.post("/public/register", json={
        "full_name": "Wrong Code", "phone": "9876500000", "email": f"{fx.unique('x')}@example.com",
        "exam_code": "EX-ZZZZ-ZZZZ", "password": "SomePass1234"})
    check("a wrong exam code is refused", bad.status_code, 404)
    check("it does not say why", "not valid" in bad.json()["detail"], True)

    r = anon.post("/public/register", json={
        "full_name": "Walk In", "email": email, "phone": "9990001111",
        "exam_code": code, "password": "WalkInPass123"})
    check("the right code registers with no login", r.status_code, 201)
    body = r.json()
    check("a candidate id is issued", body["candidate_id"].startswith("CAND-"), True)
    check("the exam code is echoed back", body["exam_code"], code)
    check("it is flagged as a new account", body["new_account"], True)

    section("a phone number is not optional")
    # An email address bounces silently. A number is how the panel reaches a
    # fresher on the day, so registration will not complete without one.
    missing = anon.post("/public/register", json={
        "full_name": "No Phone", "email": f"{fx.unique('nophone')}@example.com",
        "exam_code": code, "password": "SomePass1234"})
    check("registering without a phone is refused", missing.status_code, 422)
    check("and the field is named", "phone" in missing.text, True)

    nonsense = anon.post("/public/register", json={
        "full_name": "Bad Phone", "email": f"{fx.unique('badphone')}@example.com",
        "phone": "call me", "exam_code": code, "password": "SomePass1234"})
    check("so is something that is not a number", nonsense.status_code, 422)
    check("and so are too few digits",
          anon.post("/public/register", json={
              "full_name": "Short", "email": f"{fx.unique('short')}@example.com",
              "phone": "12345", "exam_code": code,
              "password": "SomePass1234"}).status_code, 422)

    spaced_email = f"{fx.unique('spaced')}@example.com"
    spaced = anon.post("/public/register", json={
        "full_name": "Spaced Out", "email": spaced_email, "phone": "+91 98765 43210",
        "exam_code": code, "password": "SomePass1234"})
    check("the way people actually type it is accepted", spaced.status_code, 201)
    stored = next(c for c in a.get(f"/admin/exams/{exam_id}/candidates").json()
                  if c["email"] == spaced_email)
    check("and it is stored as one number", stored["phone"], "+919876543210")

    section("the exam details come back")
    exam = body["exam"]
    check("the exam is named", exam["id"], exam_id)
    check("with its duration", exam["duration_minutes"], 90)
    check("and how many questions", exam["question_count"], 2)
    check("and the pass mark", exam["passing_percent"], 50.0)

    section("the issued credentials work")
    cand = Api()
    check("login with email, code and password",
          cand.login(email, "WalkInPass123", code).status_code, 200)
    check("the session knows who they are",
          cand.get("/auth/me").json()["candidate_id"], body["candidate_id"])
    check("the session is scoped to the exam",
          cand.get("/auth/me").json()["exam_id"], exam_id)
    by_id = Api()
    check("the candidate id works in place of the email",
          by_id.login(body["candidate_id"], "WalkInPass123", code).status_code, 200)
    check("a wrong password still fails",
          Api().login(email, "nope-nope-nope", code).status_code, 401)
    check("the code alone is not enough",
          Api().login(email, "WalkInPass123").status_code, 401)

    section("the exam code is not case sensitive")
    # A code is read off a whiteboard and typed by two hundred people. Rejecting
    # the ones who typed it in lower case gave them "that exam code is not
    # valid", which is the same answer as a wrong code, so there was nothing to
    # work out.
    lower = anon.post("/public/register", json={
        "full_name": "Lower Case", "phone": "9876500000", "email": f"lower-{uuid4().hex[:8]}@example.com",
        "exam_code": code.lower(), "password": "WalkInPass123"})
    check("registering with a lower-case code works", lower.status_code, 201)
    padded_email = f"padded-{uuid4().hex[:8]}@example.com"
    padded = anon.post("/public/register", json={
        "full_name": "Padded", "phone": "9876500000", "email": padded_email,
        "exam_code": f"  {code.lower()}  ", "password": "WalkInPass123"})
    check("surrounding space is ignored too", padded.status_code, 201)
    check("and they can sign in with the code in any case",
          Api().login(padded_email, "WalkInPass123", code.title()).status_code, 200)
    check("a genuinely wrong code is still refused",
          anon.post("/public/register", json={
              "full_name": "Nope", "phone": "9876500000", "email": f"nope-{uuid4().hex[:8]}@example.com",
              "exam_code": "NOPE-0000", "password": "WalkInPass123"}).status_code, 404)

    section("they are already enrolled")
    mine = cand.get("/candidate/exams").json()
    check("the exam is on their dashboard", len(mine), 1)
    check("and it is the one they registered for", mine[0]["id"], exam_id)

    section("registering twice")
    again = anon.post("/public/register", json={
        "full_name": "Walk In", "phone": "9876500000", "email": email, "exam_code": code,
        "password": "WalkInPass123"})
    check("the same person cannot register twice", again.status_code, 409)
    check("they are told to sign in", "already registered" in again.json()["detail"], True)

    second = fx.make_exam(a, [ids["mcq"]])
    fx.publish(a, second)
    code2 = fx.exam_code(a, second)
    a.post(f"/admin/exams/{second}/registration?open=true")
    r2 = anon.post("/public/register", json={
        "full_name": "Walk In", "phone": "9876500000", "email": email, "exam_code": code2,
        "password": "SecondPass123"})
    check("an existing candidate can join another exam", r2.status_code, 201)
    check("without a new account", r2.json()["new_account"], False)
    check("the second exam has its own password", r2.json()["exam_code"], code2)
    second_session = Api()
    check("the second exam needs its own sign-in",
          second_session.login(email, "SecondPass123", code2).status_code, 200)
    check("and the first exam's password does not open it",
          Api().login(email, "WalkInPass123", code2).status_code, 401)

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
    code3 = fx.exam_code(a, scheduled)
    a.post(f"/admin/exams/{scheduled}/registration?open=true")
    waiter_email = f"{fx.unique('waiter')}@example.com"
    w = anon.post("/public/register", json={
        "full_name": "Early Bird", "phone": "9876500000", "email": waiter_email, "exam_code": code3,
        "password": "EarlyPass123"}).json()
    waiter = Api()
    waiter.login(waiter_email, "EarlyPass123", code3)
    waiter.post(f"/candidate/exams/{scheduled}/acknowledge")

    info = waiter.get(f"/candidate/exams/{scheduled}/instructions").json()
    check("it cannot be started yet", info["can_start"], False)
    check("the reason is the schedule", "not started" in info["blocked_reason"], True)
    check("a countdown is provided", 1500 < info["seconds_until_start"] <= 1800, True)
    check("the server timestamps its own clock", "server_time" in info, True)
    check("starting early is refused",
          waiter.post(f"/candidate/exams/{scheduled}/start").status_code, 403)

    section("registration can be closed again")
    a.post(f"/admin/exams/{exam_id}/registration?open=false")
    late = anon.post("/public/register", json={
        "full_name": "Too Late", "phone": "9876500000", "email": f"{fx.unique('late')}@example.com",
        "exam_code": code, "password": "WalkInPass123"})
    check("a closed exam refuses new registrations", late.status_code, 404)

    section("the admin sees who registered")
    enrolments = a.get(f"/admin/exams/{exam_id}/enrolments").json()
    check("the walk-in appears", any(c["email"] == email for c in enrolments["candidates"]), True)
    actions = {e["action"] for e in a.get("/admin/audit").json()}
    check("public registration is audited", "public.register" in actions, True)

    for c in (a, anon, cand, by_id, waiter):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
