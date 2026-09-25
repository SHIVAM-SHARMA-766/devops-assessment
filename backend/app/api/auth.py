from __future__ import annotations

import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user
from app.config import settings
from app.core import audit, rate_limit, sessions
from app.core.codes import normalise_code
from app.core.security import (
    create_access_token,
    decode_access_token,
    new_csrf_token,
    verify_password,
)
from app.db import get_db
from app.models import Exam, ExamCandidate, Role, User
from app.schemas import LoginIn, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_session(response: Response, user: User, exam_id: int | None = None) -> None:
    session_id = secrets.token_urlsafe(16)
    token = create_access_token(user.id, user.role.value, session_id, exam_id)
    csrf = new_csrf_token()
    max_age = settings.access_token_minutes * 60

    # httpOnly so script cannot read the session; the CSRF cookie is readable
    # on purpose, because the client must echo it back in a header.
    response.set_cookie(
        settings.cookie_name, token, max_age=max_age, httponly=True,
        samesite="lax", secure=settings.cookie_secure, path="/",
    )
    response.set_cookie(
        settings.csrf_cookie_name, csrf, max_age=max_age, httponly=False,
        samesite="lax", secure=settings.cookie_secure, path="/",
    )


# There is no open account-creation endpoint. A candidate account only comes into
# existence through /public/register, which requires a valid exam code, so the
# platform cannot be used to mint accounts that belong to no exam.


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request)
    email = body.email.lower().strip()
    if not rate_limit.hit(f"login-email:{email}", settings.rate_limit_login_email):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many attempts for this account, wait a minute")
    if not rate_limit.hit(f"login-ip:{ip}", settings.rate_limit_login_ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many login attempts")

    def reject(detail: str = "Those sign-in details are not correct"):
        audit.record(db, actor_id=None, action="auth.login_failed", entity="user",
                     entity_id=email, ip=ip)
        db.commit()
        return HTTPException(status.HTTP_401_UNAUTHORIZED, detail)

    # Candidates may have been given a candidate id rather than remember an email.
    user = db.scalar(
        select(User).where(
            (func.lower(User.email) == email) | (func.upper(User.candidate_id) == email.upper())
        )
    )

    code = normalise_code(body.exam_code)
    exam_id: int | None = None

    if code:
        # Exam-scoped sign-in. The code decides which exam this session is for,
        # and the password checked is the one set for that registration.
        exam = db.scalar(select(Exam).where(Exam.registration_code == code))
        link = db.scalar(
            select(ExamCandidate).where(ExamCandidate.exam_id == exam.id,
                                        ExamCandidate.user_id == user.id)
        ) if (exam and user) else None

        # One message whichever part is wrong: a distinct "no such exam code"
        # would turn this form into a way to enumerate exams.
        if user is None or exam is None or link is None:
            raise reject()

        secret = link.password_hash or user.password_hash
        if not verify_password(body.password, secret):
            raise reject()
        exam_id = exam.id
    else:
        # No code means this can only be a staff sign-in. A candidate's password
        # belongs to a registration, not to the account, so there is nothing to
        # check it against here — and saying "you need a code" would confirm the
        # email belongs to a candidate.
        if user is None or user.role is not Role.ADMIN:
            raise reject()
        if not verify_password(body.password, user.password_hash):
            raise reject()

    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account disabled")

    user.last_login_at = datetime.now(timezone.utc)
    audit.record(db, actor_id=user.id, action="auth.login", entity="user",
                 entity_id=user.id, payload={"exam_id": exam_id}, ip=ip)
    db.commit()

    _set_session(response, user, exam_id)
    out = UserOut.model_validate(user)
    out.exam_id = exam_id
    return out


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, user: User = Depends(current_user)):
    # Returning a fresh Response here would discard these cookie deletions.
    claims = decode_access_token(request.cookies.get(settings.cookie_name) or "") or {}
    if claims.get("sid"):
        sessions.revoke(claims["sid"])
    response.delete_cookie(settings.cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")
    response.status_code = status.HTTP_204_NO_CONTENT
    return None


@router.get("/me", response_model=UserOut)
def me(request: Request, user: User = Depends(current_user)):
    claims = decode_access_token(request.cookies.get(settings.cookie_name) or "") or {}
    out = UserOut.model_validate(user)
    out.exam_id = claims.get("exam")
    return out
