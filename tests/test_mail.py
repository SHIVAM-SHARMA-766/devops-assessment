#!/usr/bin/env python3
"""Email: configured by an admin in the UI, and actually delivered.

The server details are a row in the database rather than an environment
variable, so this checks the whole path an administrator takes — fill the form,
send a test, watch a candidate's registration arrive — against a real SMTP
server started for the run.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx

MAILPIT = "assessment-test-mailpit"
NETWORK = "devops-assessment_app-net"
WEB_API = "http://localhost:8025/api/v1"


def start_mailpit() -> bool:
    """A throwaway SMTP server the API container can reach. False if it will not start."""
    subprocess.run(["docker", "rm", "-f", MAILPIT], capture_output=True, timeout=60)
    made = subprocess.run(
        ["docker", "run", "-d", "--name", MAILPIT, "--network", NETWORK,
         "-p", "8025:8025", "axllent/mailpit:latest"],
        capture_output=True, text=True, timeout=180)
    if made.returncode != 0:
        return False
    for _ in range(40):
        try:
            urllib.request.urlopen(f"{WEB_API}/messages", timeout=2).read()
            return True
        except Exception:
            time.sleep(0.5)
    return False


def inbox() -> dict:
    with urllib.request.urlopen(f"{WEB_API}/messages", timeout=5) as r:
        return json.load(r)


def message(mid: str) -> dict:
    with urllib.request.urlopen(f"http://localhost:8025/api/v1/message/{mid}", timeout=5) as r:
        return json.load(r)


def main():
    """Email settings an admin owns, and a registration that actually arrives"""
    a = admin()
    have_server = start_mailpit()
    try:
        section("nothing is sent until somebody sets it up")
        # Start from off, whatever an earlier run left behind.
        a.put("/admin/settings/mail", json={"enabled": False, "host": "", "port": 587,
                                            "security": "starttls", "from_email": "",
                                            "clear_password": True})
        state = a.get("/admin/settings/mail").json()
        check("it starts switched off", state["ready"], False)
        check("switching it on without a host is refused",
              a.put("/admin/settings/mail", json={
                  "enabled": True, "host": "", "port": 587, "security": "starttls",
                  "from_email": ""}).status_code, 422)

        section("picking a provider is the whole setup")
        catalogue = a.get("/admin/settings/mail/providers").json()
        by_id = {p["id"]: p for p in catalogue}
        check("the well-known providers are offered",
              {"gmail", "microsoft", "ses", "sendgrid", "custom"} <= set(by_id), True)
        check("each one says what to paste",
              all(p.get("username_label") and p.get("password_label") for p in catalogue), True)

        # The point of a preset: the browser cannot get the plumbing wrong.
        gmail = a.put("/admin/settings/mail", json={
            "enabled": True, "provider": "gmail", "host": "wrong.example.com",
            "port": 25, "security": "none", "username": "me@gmail.com",
            "password": "an-app-password", "from_email": "me@gmail.com"}).json()
        check("the preset decides the server, not the form", gmail["host"], "smtp.gmail.com")
        check("and the port", gmail["port"], 587)
        check("and the encryption", gmail["security"], "starttls")
        check("the choice is remembered", gmail["provider"], "gmail")

        sendgrid = a.put("/admin/settings/mail", json={
            "enabled": True, "provider": "sendgrid", "username": "my-account",
            "password": "SG.a-key", "from_email": "exams@example.com"}).json()
        check("a provider whose username is a fixed word gets it right",
              sendgrid["username"], "apikey")
        check("changing provider drops the old provider's password",
              a.put("/admin/settings/mail", json={
                  "enabled": True, "provider": "brevo", "username": "someone",
                  "from_email": "exams@example.com"}).json()["password_set"], False)

        # Where the address genuinely varies, what the admin typed survives.
        ses = a.put("/admin/settings/mail", json={
            "enabled": True, "provider": "ses", "password": "p",
            "host": "email-smtp.eu-west-1.amazonaws.com", "port": 587,
            "security": "starttls", "username": "AKIAEXAMPLE",
            "from_email": "exams@example.com"}).json()
        check("SES keeps the region the credentials were made in",
              ses["host"], "email-smtp.eu-west-1.amazonaws.com")
        check("an unknown provider falls back to a plain SMTP server",
              a.put("/admin/settings/mail", json={
                  "enabled": True, "provider": "not-a-provider", "password": "p",
                  "host": "smtp.example.net", "port": 2525, "security": "starttls",
                  "from_email": "exams@example.com"}).json()["provider"], "custom")

        section("the password is stored, never handed back")
        saved = a.put("/admin/settings/mail", json={
            "enabled": True, "host": MAILPIT, "port": 1025, "security": "none",
            "username": "exams", "password": "a-secret-nobody-should-see",
            "from_email": "exams@example.com", "from_name": "Example Assessments",
            "site_url": "https://exam.example.com/"})
        body = saved.json()
        check("the settings save", saved.status_code, 200)
        check("it knows a password is set", body["password_set"], True)
        check("but never returns it",
              "a-secret-nobody-should-see" not in json.dumps(body), True)
        check("the link is kept without a trailing slash",
              body["site_url"], "https://exam.example.com")

        again = a.put("/admin/settings/mail", json={
            "enabled": True, "host": MAILPIT, "port": 1025, "security": "none",
            "username": "exams", "from_email": "exams@example.com"}).json()
        check("saving with a blank password keeps the stored one",
              again["password_set"], True)
        cleared = a.put("/admin/settings/mail", json={
            "enabled": True, "host": MAILPIT, "port": 1025, "security": "none",
            "username": "exams", "from_email": "exams@example.com",
            "clear_password": True}).json()
        check("and it can be removed deliberately", cleared["password_set"], False)

        section("a server that is not there fails loudly, in the log")
        a.put("/admin/settings/mail", json={
            "enabled": True, "host": "no-such-host.invalid", "port": 1025,
            "security": "none", "from_email": "exams@example.com"})
        r = a.post("/admin/settings/mail/test", params={"to": "someone@example.com"})
        check("the test reports failure rather than raising", r.status_code, 200)
        check("and says it did not work", r.json()["ok"], False)
        latest = a.get("/admin/settings/mail/log").json()[0]
        check("the attempt is in the log", latest["kind"], "test")
        check("marked failed", latest["status"], "failed")
        check("with the reason kept", bool(latest["error"]), True)
        state = a.get("/admin/settings/mail").json()
        check("and the settings page remembers", state["last_test_ok"], False)

        if not have_server:
            print("    (no SMTP server available; delivery checks skipped)")
        else:
            section("a test email really arrives")
            a.put("/admin/settings/mail", json={
                "enabled": True, "host": MAILPIT, "port": 1025, "security": "none",
                "from_email": "exams@example.com", "from_name": "Example Assessments",
                "site_url": "https://exam.example.com"})
            before = inbox()["total"]
            r = a.post("/admin/settings/mail/test", params={"to": "admin@example.com"})
            check("the send reports success", r.json()["ok"], True)
            time.sleep(1)
            check("and the mailbox has one more", inbox()["total"], before + 1)

            # Nobody should have to type their own address to check their own setup.
            r = a.post("/admin/settings/mail/test")
            check("a test with no address goes to the admin setting it up",
                  r.json()["to"], os.environ.get("ADMIN_EMAIL", "admin@example.com"))
            check("and it is sent", r.json()["ok"], True)

            section("a candidate is told how to sign in")
            ids = fx.make_questions(a)
            exam = fx.make_exam(a, [ids["mcq"]], duration_minutes=45)
            fx.publish(a, exam)
            a.post(f"/admin/exams/{exam}/registration?open=true")
            code = fx.exam_code(a, exam)

            anon = Api()
            email = f"{fx.unique('mail')}@example.com"
            reg = anon.post("/public/register", json={
                "full_name": "Asha Verma", "email": email, "phone": "9876500000",
                "exam_code": code, "password": "CandPass12345"})
            check("registration works", reg.status_code, 201)
            candidate_id = reg.json()["candidate_id"]
            anon.close()

            found = None
            for _ in range(20):
                time.sleep(0.5)
                found = next((m for m in inbox()["messages"] if email in json.dumps(m)), None)
                if found:
                    break
            check("the email arrives without being waited for", bool(found), True)
            if found:
                msg = message(found["ID"])
                title = a.get(f"/admin/exams/{exam}").json()["title"]
                check("it names the exam", title in msg["Text"], True)
                check("and says how long it runs", "45 minutes" in msg["Text"], True)
                check("it carries the candidate id", candidate_id in msg["Text"], True)
                check("and the exam code", code in msg["Text"], True)
                check("it does not contain their password",
                      "CandPass12345" not in msg["Text"], True)
                check("it comes from the configured address",
                      msg["From"]["Address"], "exams@example.com")
                check("with the configured name", msg["From"]["Name"], "Example Assessments")
                check("and the link an admin set, not the request's host",
                      "https://exam.example.com" in msg["Text"], True)

            logged = a.get("/admin/settings/mail/log").json()
            theirs = next((x for x in logged if x["to"] == email), None)
            check("the send is in the log", bool(theirs), True)
            check("as a registration", theirs["kind"] if theirs else "", "registration")
            check("marked sent", theirs["status"] if theirs else "", "sent")

        section("with email off, a registration still works")
        a.put("/admin/settings/mail", json={
            "enabled": False, "host": MAILPIT, "port": 1025, "security": "none",
            "from_email": "exams@example.com"})
        ids = fx.make_questions(a)
        exam2 = fx.make_exam(a, [ids["mcq"]])
        fx.publish(a, exam2)
        a.post(f"/admin/exams/{exam2}/registration?open=true")
        anon = Api()
        quiet_email = f"{fx.unique('quiet')}@example.com"
        r = anon.post("/public/register", json={
            "full_name": "No Mail", "email": quiet_email, "phone": "9876500000",
            "exam_code": fx.exam_code(a, exam2), "password": "CandPass12345"})
        check("the candidate is registered", r.status_code, 201)
        anon.close()
        time.sleep(1.5)
        skipped = next((x for x in a.get("/admin/settings/mail/log").json()
                        if x["to"] == quiet_email), None)
        check("and the message is recorded as skipped, not lost quietly",
              skipped["status"] if skipped else "", "skipped")

        section("only an admin can read or change it")
        cand, uid, _ = fx.make_candidate(a, exam2)
        check("a candidate cannot read the settings",
              cand.get("/admin/settings/mail").status_code, 403)
        check("nor change them",
              cand.put("/admin/settings/mail", json={
                  "enabled": True, "host": "evil.example.com", "port": 25,
                  "security": "none", "from_email": "evil@example.com"}).status_code, 403)
        check("nor read who has been emailed",
              cand.get("/admin/settings/mail/log").status_code, 403)
        cand.close()
    finally:
        # Leave the installation as it was found: off, with nothing configured.
        try:
            a.put("/admin/settings/mail", json={
                "enabled": False, "host": "", "port": 587, "security": "starttls",
                "username": "", "from_email": "", "from_name": "", "reply_to": "",
                "site_url": "", "clear_password": True})
        except Exception:
            pass
        a.close()
        subprocess.run(["docker", "rm", "-f", MAILPIT], capture_output=True, timeout=60)


if __name__ == "__main__":
    sys.exit(run(main))
