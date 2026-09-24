from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import settings
from app.core import sessions
from app.core.security import csrf_matches, decode_access_token
from app.db import get_db
from app.models import Role, User

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(settings.cookie_name)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")

    claims = decode_access_token(token)
    if not claims:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired")

    # A logged-out token stays cryptographically valid, so check revocation.
    if claims.get("sid") and sessions.is_revoked(claims["sid"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session ended")

    # CSRF: a cookie alone must never be enough to perform a write.
    if request.method not in SAFE_METHODS:
        if not csrf_matches(
            request.cookies.get(settings.csrf_cookie_name),
            request.headers.get("x-csrf-token"),
        ):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF token missing or invalid")

    user = db.get(User, int(claims["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account unavailable")
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    # Authorization lives here, on the server. The frontend hiding a link is a
    # convenience, never the control.
    if user.role is not Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator access required")
    return user


def require_candidate(user: User = Depends(current_user)) -> User:
    if user.role is not Role.CANDIDATE:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Candidate access required")
    return user
