"""Admin: how this installation sends email.

Configured here rather than in the environment on purpose. Whoever runs a drive
changes mail providers, rotates an app password and moves from a test mailbox
to the company's own, and none of that should need a deploy or a person with
shell access.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, require_admin
from app.core import audit
from app.db import get_db
from app.models import EmailLog, MailSettings, User
from app.schemas import MailSettingsIn, MailSettingsOut
from app.services import mail_providers, mailer

router = APIRouter(prefix="/admin", tags=["admin:settings"])


def _row(db: Session) -> MailSettings:
    """The single settings row, created empty the first time it is asked for."""
    config = mailer.load(db)
    if config is None:
        config = MailSettings()
        db.add(config)
        db.commit()
        db.refresh(config)
    return config


def _out(config: MailSettings) -> dict:
    """What the browser is allowed to see: everything but the password."""
    return {
        "enabled": config.enabled, "provider": config.provider or "custom",
        "host": config.host, "port": config.port,
        "security": config.security, "username": config.username or "",
        "from_email": config.from_email, "from_name": config.from_name,
        "reply_to": config.reply_to or "", "site_url": config.site_url or "",
        # The password itself never leaves the server; the form only needs to
        # know whether there is one, so it can say "leave blank to keep it".
        "password_set": bool(config.password_encrypted),
        "last_test_at": config.last_test_at,
        "last_test_ok": config.last_test_ok,
        "last_error": config.last_error,
        "ready": mailer.configured(config),
    }


@router.get("/settings/mail", response_model=MailSettingsOut)
def read_mail_settings(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _out(_row(db))


@router.put("/settings/mail", response_model=MailSettingsOut)
def write_mail_settings(
    body: MailSettingsIn, request: Request,
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    config = _row(db)
    preset = mail_providers.get(body.provider)
    # A stored password belongs to the provider it was made for. Moving from
    # Gmail to SES must not silently carry a Gmail app password across, where
    # it would fail as an authentication error nobody can explain.
    moved = preset["id"] != (config.provider or "custom")

    config.enabled = body.enabled
    config.provider = preset["id"]
    # The preset owns the host, port and encryption. Someone who picked Gmail
    # should not be able to end up on Gmail's address with SSL on 587, which
    # fails as a twenty-second timeout with nothing in it to read. Only the
    # providers whose address genuinely varies — SES by region, Zoho by data
    # centre, a server of your own — take one from the browser at all.
    if preset["id"] != "custom" and not preset.get("host_editable"):
        config.host, config.port, config.security = (
            preset["host"], preset["port"], preset["security"])
    else:
        config.host = body.host.strip() or preset["host"]
        config.port = body.port
        config.security = body.security
    # Some providers' username is a fixed word, and getting it wrong is the
    # single commonest reason a correct API key is rejected.
    config.username = (preset.get("username_fixed") or body.username.strip()) or None
    config.from_email = body.from_email.strip()
    config.from_name = body.from_name.strip()
    config.reply_to = body.reply_to.strip() or None
    config.site_url = body.site_url.strip().rstrip("/") or None

    # An empty password means "keep the one you have", which is what every
    # settings form that shows a saved password as blank has to mean. Clearing
    # it is asked for explicitly.
    if body.clear_password or (moved and not body.password):
        config.password_encrypted = None
    elif body.password:
        config.password_encrypted = mailer.encrypt(body.password)

    if config.enabled and not (config.host and config.from_email):
        raise HTTPException(422, "A host and a from address are needed before "
                                 "email can be switched on")

    db.commit()
    db.refresh(config)
    audit.record(db, actor_id=admin.id, action="settings.mail", entity="settings",
                 entity_id=config.id,
                 payload={"enabled": config.enabled, "host": config.host,
                          "from": config.from_email},
                 ip=client_ip(request))
    db.commit()
    return _out(config)


@router.get("/settings/mail/providers")
def mail_service_providers(_: User = Depends(require_admin)):
    """Gmail, Microsoft, SES and the rest, with what to paste for each.

    Public documentation rather than configuration: it is here so the form can
    say "the username is literally the word apikey" at the moment somebody is
    typing it, instead of after a rejected login.
    """
    return mail_providers.PROVIDERS


@router.post("/settings/mail/test")
def send_test_email(
    request: Request, to: str = Query(default="", max_length=255),
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    """Prove the settings work before an exam depends on them.

    With no address given it goes to the admin doing the setting up, which is
    the one mailbox they can certainly check.
    """
    to = to.strip() or admin.email
    config = _row(db)
    if not (config.host and config.from_email):
        raise HTTPException(422, "Set a host and a from address first")

    ok, error = True, None
    try:
        mailer.deliver(config, to, "Test from the assessment platform",
                       mailer.test_body(by=admin.email))
    except Exception as exc:                        # noqa: BLE001
        ok, error = False, str(exc)[:500]

    config.last_test_at = datetime.now(timezone.utc)
    config.last_test_ok = ok
    config.last_error = error
    db.add(EmailLog(to_email=to[:255], subject="Test from the assessment platform",
                    kind="test", status="sent" if ok else "failed", error=error))
    db.commit()
    return {"ok": ok, "error": error, "to": to}


@router.get("/settings/mail/log")
def mail_log(limit: int = Query(50, le=200), db: Session = Depends(get_db),
             _: User = Depends(require_admin)):
    """What has been sent, and what failed. Asked on the morning of an exam."""
    rows = db.scalars(
        select(EmailLog).order_by(EmailLog.id.desc()).limit(limit)).all()
    return [
        {"id": r.id, "to": r.to_email, "subject": r.subject, "kind": r.kind,
         "status": r.status, "error": r.error, "at": r.created_at}
        for r in rows
    ]
