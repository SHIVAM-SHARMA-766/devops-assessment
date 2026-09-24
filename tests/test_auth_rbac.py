#!/usr/bin/env python3
import sys, uuid
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run


def main():
    """Authentication, RBAC and CSRF"""
    section("registration and login")
    email = f"cand-{uuid.uuid4().hex[:8]}@example.com"
    cand = Api()
    r = cand.register(email, "Test Candidate", "CandPass12345")
    check("candidate can register", r.status_code, 201)
    check("registration returns the candidate role", r.json().get("role"), "candidate")
    check("registration logs the user in", cand.get("/auth/me").status_code, 200)

    r = cand.register(email, "Duplicate", "CandPass12345")
    check("duplicate email is rejected", r.status_code, 409)

    r = Api().register(f"x-{uuid.uuid4().hex[:6]}@example.com", "Weak", "short")
    check("short password is rejected", r.status_code, 422)

    anon = Api()
    check("wrong password is rejected", anon.login(email, "WrongPass123").status_code, 401)
    check("unknown email is rejected",
          anon.login("nobody@example.com", "whatever123").status_code, 401)

    section("privilege escalation")
    esc = Api()
    r = esc.post("/auth/register", json={
        "email": f"esc-{uuid.uuid4().hex[:6]}@example.com",
        "full_name": "Escalate", "password": "EscPass12345", "role": "admin",
    })
    check("role in the request body is ignored", r.json().get("role"), "candidate")

    section("server-side authorization")
    check("candidate cannot list questions", cand.get("/admin/questions").status_code, 403)
    check("candidate cannot list exams", cand.get("/admin/exams").status_code, 403)
    check("candidate cannot read the audit log", cand.get("/admin/audit").status_code, 403)
    check("candidate cannot create a question",
          cand.post("/admin/questions", json={}).status_code, 403)

    anon2 = Api()
    check("anonymous cannot reach admin", anon2.get("/admin/exams").status_code, 401)
    check("anonymous cannot reach candidate routes", anon2.get("/candidate/exams").status_code, 401)

    a = admin()
    check("admin can list questions", a.get("/admin/questions").status_code, 200)
    check("admin is not a candidate", a.get("/candidate/exams").status_code, 403)

    section("CSRF")
    raw = Api()
    raw.login(email, "CandPass12345")
    # Same cookies, but no X-CSRF-Token header: a cross-site form post.
    resp = raw.http.post("/auth/logout")
    check("write without a CSRF header is refused", resp.status_code, 403)
    check("write with the CSRF header succeeds", raw.post("/auth/logout").status_code, 204)

    section("session")
    check("logged-out session is rejected", raw.get("/auth/me").status_code, 401)

    for c in (cand, anon, anon2, esc, a, raw):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
