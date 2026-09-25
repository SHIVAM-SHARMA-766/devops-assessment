"""Human-transcribable codes.

Exam codes and candidate ids are read aloud, written on whiteboards and typed
from memory, so the alphabet leaves out every pair that gets confused in that
setting: 0/O, 1/I/L.
"""

from __future__ import annotations

import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _random(length: int) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def unique_exam_code(db: Session, attempts: int = 40) -> str:
    """A code no other exam holds.

    Uniqueness is also a database constraint; this loop is what keeps the
    common case from ever reaching it.
    """
    from app.models import Exam

    for _ in range(attempts):
        code = f"EX-{_random(4)}-{_random(4)}"
        if not db.scalar(select(Exam).where(Exam.registration_code == code)):
            return code
    raise RuntimeError("could not allocate a unique exam code")


def unique_candidate_id(db: Session, attempts: int = 40) -> str:
    from app.models import User

    for _ in range(attempts):
        code = "CAND-" + _random(6)
        if not db.scalar(select(User).where(User.candidate_id == code)):
            return code
    raise RuntimeError("could not allocate a unique candidate id")
