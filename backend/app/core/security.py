"""Password hashing, session tokens, CSRF and practical-flag derivation."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError, InvalidHashError

from app.config import settings

_hasher = PasswordHasher()
ALGORITHM = "HS256"


def hash_password(raw: str) -> str:
    return _hasher.hash(raw)


def verify_password(raw: str, hashed: str) -> bool:
    try:
        _hasher.verify(hashed, raw)
        return True
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(hashed: str) -> bool:
    try:
        return _hasher.check_needs_rehash(hashed)
    except Exception:
        return False


def create_access_token(user_id: int, role: str, session_id: str,
                        exam_id: int | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "sid": session_id,
        # Candidate sessions are scoped to the exam they signed in for, so a
        # code for one exam cannot reach another the same person registered for.
        "exam": exam_id,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def csrf_matches(cookie_value: str | None, header_value: str | None) -> bool:
    """Double-submit cookie check, compared in constant time."""
    if not cookie_value or not header_value:
        return False
    return hmac.compare_digest(cookie_value, header_value)


def derive_flag(attempt_id: int, question_id: int, prefix: str = "FLAG") -> str:
    """Per-candidate answer for a practical question.

    Two candidates on the same task get different flags, so a leaked answer
    does not score for anyone else and identifies who leaked it. The flag is
    never stored: it is recomputed to grade, and recomputed to plant.
    """
    digest = hmac.new(
        settings.flag_secret.encode(),
        f"{attempt_id}:{question_id}".encode(),
        hashlib.sha256,
    ).hexdigest()[:16]
    return f"{prefix}{{{digest}}}"
