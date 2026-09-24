from __future__ import annotations

import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user
from app.config import settings
from app.core import audit, rate_limit, sessions
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    new_csrf_token,
    verify_password,
)
from app.db import get_db
from app.models import Role, User
from app.schemas import LoginIn, RegisterIn, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_session(response: Response, user: User) -> None:
    session_id = secrets.token_urlsafe(16)
    token = create_access_token(user.id, user.role.value, session_id)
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


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request)
    if not rate_limit.hit(f"register:{ip}", settings.rate_limit_register_ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many registrations, slow down")

    email = body.email.lower().strip()
    existing = db.scalar(select(User).where(func.lower(User.email) == email))
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with that email already exists")

    user = User(
        email=email,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        # Self-registration always creates a candidate. Admin is never a
        # value a request body can set.
        role=Role.CANDIDATE,
        phone=body.phone,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    audit.record(db, actor_id=user.id, action="auth.register", entity="user", entity_id=user.id, ip=ip)
    db.commit()

    _set_session(response, user)
    return user


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request)
    email = body.email.lower().strip()
    if not rate_limit.hit(f"login-email:{email}", settings.rate_limit_login_email):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many attempts for this account, wait a minute")
    if not rate_limit.hit(f"login-ip:{ip}", settings.rate_limit_login_ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many login attempts")

    # Candidates are given a candidate id, not an email, so accept either.
    user = db.scalar(
        select(User).where(
            (func.lower(User.email) == email) | (func.upper(User.candidate_id) == email.upper())
        )
    )
    # Same message and same work either way: do not leak which emails exist.
    if user is None or not verify_password(body.password, user.password_hash):
        audit.record(db, actor_id=None, action="auth.login_failed", entity="user",
                     entity_id=email, ip=ip)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")

    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account disabled")

    user.last_login_at = datetime.now(timezone.utc)
    audit.record(db, actor_id=user.id, action="auth.login", entity="user", entity_id=user.id, ip=ip)
    db.commit()

    _set_session(response, user)
    return user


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
def me(user: User = Depends(current_user)):
    return user
