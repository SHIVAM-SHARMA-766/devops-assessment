"""Unauthenticated registration.

A candidate should not need an account in order to get an account. They arrive
with an exam code, fill one form, and leave with a candidate id and a password.
Nothing here requires a session, so every endpoint is rate limited and none of
them reveal anything about an exam the caller could not already name.
"""

from __future__ import annotations

import secrets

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
from app.core.codes import normalise_code, unique_candidate_id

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
                "You are already registered for this exam. Sign in with your "
                "email, this exam code and the password you chose.")

        # Known candidate, new exam: a second registration with its own password.
        # Their other exam's password is untouched, so one leaking does not open
        # the other, and this cannot be used to reset an existing one.
        db.add(ExamCandidate(exam_id=exam.id, user_id=existing.id,
                             password_hash=hash_password(body.password)))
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
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "That email is already registered") from None

    audit.record(db, actor_id=user.id, action="public.register", entity="exam",
                 entity_id=exam.id, payload={"candidate_id": candidate_id}, ip=ip)
    db.commit()

    return {
        "registered": True,
        "new_account": True,
        "candidate_id": candidate_id,
        "email": user.email,
        "exam_code": exam.registration_code,
        "exam": _exam_details(exam),
        "message": "You can sign in with your email, the exam code and your password.",
    }
