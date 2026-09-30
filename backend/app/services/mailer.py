"""Sending email, with the server's details configured by an admin in the UI.

Nothing here is hardcoded and nothing lives in the environment: the host, the
credentials and the addresses are a row in the database that an administrator
edits, because the people running a hiring drive change mail providers, rotate
an app password and move from a test mailbox to the company's own — none of
which should need a deploy.

Every attempt is written to `email_log` whether it worked or not. "Did the
candidate get their exam code?" is a question somebody asks on the morning of
an exam, and it deserves an answer that is not a guess.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import smtplib
import ssl
from email.message import EmailMessage

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import EmailLog, MailSettings

log = logging.getLogger("mailer")

# A send that hangs is worse than one that fails: this runs while somebody is
# waiting for a page.
TIMEOUT = 15


def _box() -> Fernet:
    """A key derived from SECRET_KEY, so the password is not readable in a dump."""
    digest = hashlib.sha256(f"mail:{settings.secret_key}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(value: str) -> str:
    return _box().encrypt(value.encode()).decode()


def decrypt(value: str | None) -> str:
    if not value:
        return ""
    try:
        return _box().decrypt(value.encode()).decode()
    except InvalidToken:
        # SECRET_KEY changed, or the row was copied from another installation.
        log.warning("stored mail password could not be decrypted")
        return ""


def load(db: Session) -> MailSettings | None:
    return db.scalar(select(MailSettings).order_by(MailSettings.id).limit(1))


def configured(config: MailSettings | None) -> bool:
    return bool(config and config.enabled and config.host and config.from_email)


def _record(db: Session, to: str, subject: str, kind: str, status: str,
            error: str | None = None, exam_id: int | None = None) -> None:
    db.add(EmailLog(to_email=to[:255], subject=subject[:255], kind=kind,
                    status=status, error=(error or None), exam_id=exam_id))
    db.commit()


def deliver(config: MailSettings, to: str, subject: str, body: str) -> None:
    """Hand one message to the server. Raises if the server will not take it."""
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"{config.from_name} <{config.from_email}>" if config.from_name \
        else config.from_email
    message["To"] = to
    if config.reply_to:
        message["Reply-To"] = config.reply_to
    message.set_content(body)

    password = decrypt(config.password_encrypted)
    if config.security == "ssl":
        server = smtplib.SMTP_SSL(config.host, config.port, timeout=TIMEOUT,
                                  context=ssl.create_default_context())
    else:
        server = smtplib.SMTP(config.host, config.port, timeout=TIMEOUT)
    try:
        if config.security == "starttls":
            server.starttls(context=ssl.create_default_context())
        if config.username:
            server.login(config.username, password)
        server.send_message(message)
    finally:
        try:
            server.quit()
        except Exception:      # noqa: BLE001 - the message is already sent
            pass


def send(db: Session, to: str, subject: str, body: str, kind: str,
         exam_id: int | None = None) -> bool:
    """Send if this installation can, record what happened either way.

    Never raises. A candidate's registration must not fail because a mail
    server is down, and an admin should be able to see that it was.
    """
    config = load(db)
    if not configured(config):
        _record(db, to, subject, kind, "skipped", "email is not set up", exam_id)
        return False
    try:
        deliver(config, to, subject, body)
    except Exception as exc:                        # noqa: BLE001
        log.warning("mail to %s failed: %s", to, exc)
        _record(db, to, subject, kind, "failed", str(exc)[:500], exam_id)
        return False
    _record(db, to, subject, kind, "sent", None, exam_id)
    return True


# --------------------------------------------------------------- messages --
def registration_body(*, name: str, candidate_id: str, exam_title: str,
                      exam_code: str, url: str, starts_at: str | None,
                      duration_minutes: int) -> str:
    """What a candidate needs on the morning of the exam, and nothing else."""
    when = f"\nWhen:          {starts_at}" if starts_at else ""
    return f"""Hello {name},

You are registered for {exam_title}.

Sign in with all three of these — you will not get in with two:

  Candidate ID:  {candidate_id}
  Exam code:     {exam_code}
  Password:      the one you chose when you registered
{when}
Where:         {url}
How long:      {duration_minutes} minutes

Keep this email. If you lose the exam code you cannot sign in, and nobody can
recover the password you chose.

On the day: use a laptop or desktop with a keyboard, sit somewhere with a
steady connection, and stay in the exam window once you start — leaving it is
recorded.

Good luck.
"""


def test_body(*, by: str) -> str:
    return f"""This is a test from the assessment platform.

If you are reading it, the mail settings work: the server accepted the message
and delivered it here.

Sent by {by}.
"""
