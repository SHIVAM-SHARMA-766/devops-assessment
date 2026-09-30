"""Unauthenticated registration.

A candidate should not need an account in order to get an account. They arrive
with an exam code, fill one form, and leave with a candidate id and a password.
Nothing here requires a session, so every endpoint is rate limited and none of
them reveal anything about an exam the caller could not already name.
"""

from __future__ import annotations

import logging
import secrets

from fastapi import (APIRouter, BackgroundTasks, Depends, File, Form, HTTPException,
                     Request, UploadFile, status)
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.deps import client_ip
from app.config import settings
from app.core import audit, rate_limit
from app.core.security import hash_password
from app.db import SessionLocal, get_db
from app.models import (Exam, ExamCandidate, ExamStatus, FieldType, FormSubmission,
                        RegistrationForm, Role, UploadedFile, User)
from app.schemas import PublicRegisterIn
from app.services import mailer
from app.core.codes import normalise_code, unique_candidate_id
from app.services import uploads

log = logging.getLogger("public")

router = APIRouter(prefix="/public", tags=["public"])

def _find_exam(db: Session, code: str) -> Exam:
    exam = db.scalar(select(Exam).where(Exam.registration_code == normalise_code(code)))
    # One message for a wrong code, a closed exam and an unpublished one: the
    # form must not become a way to probe which codes exist.
    if (exam is None
            or not exam.registration_open
            or exam.status not in (ExamStatus.SCHEDULED, ExamStatus.LIVE)):
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            "That exam code is not valid, or registration has closed")
    return exam


def _exam_details(exam: Exam) -> dict:
    return {
        "id": exam.id,
        "title": exam.title,
        "description": exam.description,
        "duration_minutes": exam.duration_minutes,
        "starts_at": exam.starts_at,
        "ends_at": exam.ends_at,
        "question_count": len(exam.exam_questions),
        "total_marks": sum(q.effective_marks for q in exam.exam_questions),
        "passing_percent": exam.passing_percent,
    }


def _form_for(db: Session, exam: Exam) -> RegistrationForm | None:
    if not exam.form_id:
        return None
    return db.scalar(
        select(RegistrationForm)
        .where(RegistrationForm.id == exam.form_id)
        .options(selectinload(RegistrationForm.fields))
    )


def _check_form(db: Session, exam: Exam, values: dict) -> tuple[RegistrationForm | None, dict, list]:
    """Validate the answers against the form, and return what to store.

    Enforced here and not only in the browser: a form that can be skipped by
    posting straight at the API is not a requirement, it is a suggestion.
    """
    form = _form_for(db, exam)
    if form is None:
        return None, {}, []

    cleaned: dict = {}
    snapshot = []
    for field in form.fields:
        snapshot.append({"key": field.key, "label": field.label, "type": field.type.value})
        raw = values.get(field.key)

        if field.type is FieldType.FILE:
            file_id = raw
            if file_id in (None, "", 0):
                if field.required:
                    raise HTTPException(422, f"{field.label} is required")
                continue
            record = db.get(UploadedFile, int(file_id))
            # An upload belongs to the registration that claims it, once. A
            # guessed id must not attach someone else's CV to this candidate.
            if record is None or record.claimed or record.exam_id != exam.id:
                raise HTTPException(422, f"{field.label}: upload that file again")
            cleaned[field.key] = record.id
            continue

        if field.type is FieldType.CHECKBOX:
            cleaned[field.key] = bool(raw)
            if field.required and not raw:
                raise HTTPException(422, f"{field.label} is required")
            continue

        text = "" if raw is None else str(raw).strip()
        if not text:
            if field.required:
                raise HTTPException(422, f"{field.label} is required")
            continue
        if len(text) > 2000:
            raise HTTPException(422, f"{field.label} is too long")
        if field.type is FieldType.SELECT and text not in (field.options or []):
            raise HTTPException(422, f"{field.label}: choose one of the options")
        cleaned[field.key] = text

    return form, cleaned, snapshot


def _save_form(db: Session, exam: Exam, user_id: int,
               form: RegistrationForm | None, values: dict, snapshot: list) -> None:
    if form is None:
        return
    db.add(FormSubmission(form_id=form.id, exam_id=exam.id, user_id=user_id,
                          values=values, schema_snapshot=snapshot))
    for field_key, value in values.items():
        record = db.get(UploadedFile, value) if isinstance(value, int) else None
        if record is not None:
            record.user_id = user_id
            record.field_key = field_key
            record.claimed = True


@router.get("/exams/{code}/form")
def exam_form(code: str, request: Request, db: Session = Depends(get_db)):
    """The extra details this exam asks for, if any.

    Behind the exam code, so it is no more of a disclosure than the exam page
    the candidate is already looking at.
    """
    if not rate_limit.hit(f"public-form:{client_ip(request)}", settings.rate_limit_register_ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Slow down")
    exam = _find_exam(db, code)
    form = _form_for(db, exam)
    if form is None:
        return {"form": None}
    return {
        "form": {
            "id": form.id, "name": form.name, "description": form.description,
            "fields": [
                {"key": f.key, "label": f.label, "help_text": f.help_text,
                 "type": f.type.value, "required": f.required, "options": f.options}
                for f in form.fields
            ],
        },
        "max_file_mb": settings.upload_max_mb,
    }


@router.post("/uploads", status_code=status.HTTP_201_CREATED)
async def upload(
    request: Request,
    exam_code: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Attach a document while filling the registration form.

    Unauthenticated by necessity — the candidate has no account yet — so it is
    rate limited, tied to a valid exam code, capped in size, and the type is
    decided by reading the bytes rather than believing the browser.
    """
    ip = client_ip(request)
    if not rate_limit.hit(f"public-upload:{ip}", settings.rate_limit_register_ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many uploads from this network, wait a moment")
    exam = _find_exam(db, exam_code)

    data = await file.read(settings.upload_max_mb * 1024 * 1024 + 1)
    try:
        stored, media_type, digest = uploads.store(data)
    except uploads.RejectedUpload as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from None

    record = UploadedFile(
        exam_id=exam.id,
        filename=(file.filename or "document")[:255],
        content_type=media_type,
        size_bytes=len(data),
        sha256=digest,
        stored_name=stored,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return {"id": record.id, "filename": record.filename,
            "content_type": record.content_type, "size_bytes": record.size_bytes}


def _email_registration(user_id: int, exam_id: int, base_url: str) -> None:
    """Send the candidate what they need to sign in, if email is set up.

    Runs after the response, on its own session, and swallows everything:
    registration has already happened, and a mail server having a bad morning
    is not the candidate's problem. What went wrong is in the email log.
    """
    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        exam = db.get(Exam, exam_id)
        if not (user and exam):
            return
        config = mailer.load(db)
        site = (config.site_url if config and config.site_url else base_url)
        mailer.send(
            db, user.email,
            f"You are registered for {exam.title}",
            mailer.registration_body(
                name=user.full_name, candidate_id=user.candidate_id or "",
                exam_title=exam.title, exam_code=exam.registration_code or "",
                url=site,
                starts_at=exam.starts_at.strftime("%d %B %Y, %H:%M UTC") if exam.starts_at else None,
                duration_minutes=exam.duration_minutes),
            kind="registration", exam_id=exam.id)
    except Exception:                               # noqa: BLE001
        log.exception("could not send the registration email")
    finally:
        db.close()


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: PublicRegisterIn, request: Request, background: BackgroundTasks,
             db: Session = Depends(get_db)):
    ip = client_ip(request)
    if not rate_limit.hit(f"public-register:{ip}", settings.rate_limit_register_ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many registrations from this network, wait a moment")

    exam = _find_exam(db, body.exam_code)
    # Checked before anything is written: a registration that fails the form
    # must not leave half an account behind.
    form, form_values, snapshot = _check_form(db, exam, body.form_values)
    email = body.email.lower().strip()
    existing = db.scalar(select(User).where(func.lower(User.email) == email))

    if existing is not None:
        if existing.role is not Role.CANDIDATE:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "That email belongs to a staff account")
        already = db.scalar(select(ExamCandidate).where(
            ExamCandidate.exam_id == exam.id, ExamCandidate.user_id == existing.id))
        if already:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "You are already registered for this exam. Sign in with your "
                "email, this exam code and the password you chose.")

        # Known candidate, new exam: a second registration with its own password.
        # Their other exam's password is untouched, so one leaking does not open
        # the other, and this cannot be used to reset an existing one.
        db.add(ExamCandidate(exam_id=exam.id, user_id=existing.id,
                             password_hash=hash_password(body.password)))
        _save_form(db, exam, existing.id, form, form_values, snapshot)
        audit.record(db, actor_id=existing.id, action="public.enrol_existing",
                     entity="exam", entity_id=exam.id, ip=ip)
        db.commit()
        return {
            "registered": True,
            "new_account": False,
            "candidate_id": existing.candidate_id,
            "email": existing.email,
            "exam_code": exam.registration_code,
            "exam": _exam_details(exam),
            "message": ("You already had an account, so this exam was added to it. "
                        "Sign in with the password you just chose."),
        }

    candidate_id = unique_candidate_id(db)
    user = User(
        email=email,
        full_name=body.full_name.strip(),
        phone=body.phone,
        # Candidates have no account-wide password: everything is per exam.
        password_hash=hash_password(secrets.token_urlsafe(32)),
        role=Role.CANDIDATE,          # never taken from the request body
        candidate_id=candidate_id,
    )
    db.add(user)
    try:
        db.flush()
        db.add(ExamCandidate(exam_id=exam.id, user_id=user.id,
                             password_hash=hash_password(body.password)))
        _save_form(db, exam, user.id, form, form_values, snapshot)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "That email is already registered") from None

    audit.record(db, actor_id=user.id, action="public.register", entity="exam",
                 entity_id=exam.id, payload={"candidate_id": candidate_id}, ip=ip)
    db.commit()

    # After the commit and in the background: a candidate is registered whether
    # or not a mail server answers, and they should not wait for one either.
    background.add_task(_email_registration, user.id, exam.id, str(request.base_url).rstrip("/"))

    return {
        "registered": True,
        "new_account": True,
        "candidate_id": candidate_id,
        "email": user.email,
        "exam_code": exam.registration_code,
        "exam": _exam_details(exam),
        "message": "You can sign in with your email, the exam code and your password.",
    }
