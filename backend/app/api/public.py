"""Unauthenticated registration.

A candidate should not need an account in order to get an account. They arrive
with an exam code, fill one form, and leave with a candidate id and a password.
Nothing here requires a session, so every endpoint is rate limited and none of
them reveal anything about an exam the caller could not already name.
"""

from __future__ import annotations

import hmac
import secrets
import string

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import client_ip
from app.config import settings
from app.core import audit, rate_limit
from app.core.security import hash_password
from app.db import get_db
from app.models import Exam, ExamCandidate, ExamStatus, Role, User
from app.schemas import PublicRegisterIn

router = APIRouter(prefix="/public", tags=["public"])

# No 0/O or 1/I: these get read aloud and written down in an exam hall.
ID_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
PASSWORD_ALPHABET = string.ascii_letters.replace("l", "").replace("O", "") + string.digits


def _new_candidate_id(db: Session) -> str:
    for _ in range(30):
        code = "CAND-" + "".join(secrets.choice(ID_ALPHABET) for _ in range(6))
        if not db.scalar(select(User).where(User.candidate_id == code)):
            return code
    raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                        "Could not allocate a candidate id, please try again")


def _new_password() -> str:
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(10))


def _find_exam(db: Session, code: str) -> Exam:
    code = code.strip()
    candidates = db.scalars(
        select(Exam).where(
            Exam.registration_open.is_(True),
            Exam.status.in_([ExamStatus.SCHEDULED, ExamStatus.LIVE]),
            Exam.registration_code.isnot(None),
        )
    ).all()
    for exam in candidates:
        if hmac.compare_digest((exam.registration_code or "").strip().lower(), code.lower()):
            return exam
    # One message for a wrong code, a closed exam and an unpublished one: the
    # form must not become a way to probe which codes exist.
    raise HTTPException(status.HTTP_404_NOT_FOUND,
                        "That exam code is not valid, or registration has closed")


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


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: PublicRegisterIn, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    if not rate_limit.hit(f"public-register:{ip}", settings.rate_limit_register_ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many registrations from this network, wait a moment")

    exam = _find_exam(db, body.exam_code)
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
                "You are already registered for this exam. Sign in with the "
                "candidate id and password you were given.")

        # Known candidate, new exam: enrol them, but never reissue a password —
        # that would be an unauthenticated password reset for anyone who knows
        # an email address and a public exam code.
        db.add(ExamCandidate(exam_id=exam.id, user_id=existing.id))
        audit.record(db, actor_id=existing.id, action="public.enrol_existing",
                     entity="exam", entity_id=exam.id, ip=ip)
        db.commit()
        return {
            "registered": True,
            "new_account": False,
            "candidate_id": existing.candidate_id,
            "password": None,
            "exam": _exam_details(exam),
            "message": ("You already have an account, so it has been added to your "
                        "existing login. Use the password you were given before."),
        }

    candidate_id = _new_candidate_id(db)
    password = _new_password()
    user = User(
        email=email,
        full_name=body.full_name.strip(),
        phone=body.phone,
        password_hash=hash_password(password),
        role=Role.CANDIDATE,          # never taken from the request body
        candidate_id=candidate_id,
    )
    db.add(user)
    try:
        db.flush()
        db.add(ExamCandidate(exam_id=exam.id, user_id=user.id))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "That email is already registered") from None

    audit.record(db, actor_id=user.id, action="public.register", entity="exam",
                 entity_id=exam.id, payload={"candidate_id": candidate_id}, ip=ip)
    db.commit()

    # The password is returned exactly once, here. It is hashed in the database
    # and cannot be read back.
    return {
        "registered": True,
        "new_account": True,
        "candidate_id": candidate_id,
        "password": password,
        "exam": _exam_details(exam),
        "message": "Save these details. The password is shown only once.",
    }
