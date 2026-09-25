#!/usr/bin/env python3
import sys, uuid
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
import fixtures as fx
from runner import check, section, run


def main():
    """Authentication, RBAC and CSRF"""
    a = admin()
    ids = fx.make_questions(a)
    exam_id = fx.make_exam(a, [ids["mcq"]])
    fx.publish(a, exam_id)
    code = fx.exam_code(a, exam_id)
    a.post(f"/admin/exams/{exam_id}/registration?open=true")

    section("accounts only exist through an exam")
    anon = Api()
    check("there is no open account-creation endpoint",
          anon.post("/auth/register", json={
              "email": "x@example.com", "full_name": "X", "password": "Passw0rd123"}
          ).status_code, 404)

    email = f"{fx.unique('cand')}@example.com"
    r = anon.post("/public/register", json={
        "full_name": "Test Candidate", "email": email,
        "exam_code": code, "password": "CandPass12345"})
    check("registering with a valid code works", r.status_code, 201)
    check("registration does not sign you in", Api().get("/auth/me").status_code, 401)

    weak = anon.post("/public/register", json={
        "full_name": "Weak", "email": f"{fx.unique('w')}@example.com",
        "exam_code": code, "password": "short"})
    check("a short password is refused", weak.status_code, 422)

    section("signing in needs all three")
    cand = Api()
    check("email and password alone are not enough",
          cand.login(email, "CandPass12345").status_code, 401)
    check("a wrong exam code is refused",
          cand.login(email, "CandPass12345", "EX-ZZZZ-ZZZZ").status_code, 401)
    check("a wrong password is refused",
          cand.login(email, "WrongPass123", code).status_code, 401)
    check("all three together sign in",
          cand.login(email, "CandPass12345", code).status_code, 200)
    check("the session is scoped to that exam",
          cand.get("/auth/me").json()["exam_id"], exam_id)

    section("failures are indistinguishable")
    unknown = Api().login("nobody@example.com", "whatever123", code)
    wrongpw = Api().login(email, "whatever123", code)
    check("an unknown email and a wrong password give the same status",
          unknown.status_code, wrongpw.status_code)
    check("and the same message",
          unknown.json()["detail"], wrongpw.json()["detail"])

    section("privilege escalation")
    esc = Api().post("/public/register", json={
        "full_name": "Escalate", "email": f"{fx.unique('esc')}@example.com",
        "exam_code": code, "password": "EscPass12345", "role": "admin"})
    check("a role in the request body is ignored", esc.status_code, 201)
    escalated = Api()
    escalated.login(f"{fx.unique('nope')}@example.com", "x", code)
    check("that account is not an admin",
          a.get("/admin/candidates?search=Escalate").json()[0]["role"], "candidate")

    section("server-side authorization")
    check("candidate cannot list questions", cand.get("/admin/questions").status_code, 403)
    check("candidate cannot list exams", cand.get("/admin/exams").status_code, 403)
    check("candidate cannot read the audit log", cand.get("/admin/audit").status_code, 403)
    check("candidate cannot create a question",
          cand.post("/admin/questions", json={}).status_code, 403)

    anon2 = Api()
    check("anonymous cannot reach admin", anon2.get("/admin/exams").status_code, 401)
    check("anonymous cannot reach candidate routes", anon2.get("/candidate/exams").status_code, 401)

    check("admin can list questions", a.get("/admin/questions").status_code, 200)
    check("admin is not a candidate", a.get("/candidate/exams").status_code, 403)
    check("admin signs in without an exam code",
          Api().login("admin@example.com", "AdminPass12345").status_code, 200)

    section("CSRF")
    raw = Api()
    raw.login(email, "CandPass12345", code)
    resp = raw.http.post("/auth/logout")
    check("write without a CSRF header is refused", resp.status_code, 403)
    check("write with the CSRF header succeeds", raw.post("/auth/logout").status_code, 204)

    section("session")
    check("logged-out session is rejected", raw.get("/auth/me").status_code, 401)

    for c in (a, anon, anon2, cand, esc if hasattr(esc, "close") else Api()):
        try: c.close()
        except Exception: pass


if __name__ == "__main__":
    sys.exit(run(main))
