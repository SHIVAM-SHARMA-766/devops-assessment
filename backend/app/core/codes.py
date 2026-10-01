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


def normalise_code(code: str | None) -> str:
    """The one spelling of an exam code that is ever compared or stored.

    A code is read off a whiteboard and typed by two hundred people. Some of
    them will type it in lower case, and the answer they got for that was "that
    exam code is not valid" — which is the same answer as a wrong code, so
    there was nothing to work out. The alphabet is upper case by construction,
    so folding case loses nothing.
    """
    return (code or "").strip().upper()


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


# Short prefixes for the tags a bank actually collects. Anything not here
# falls back to the tag's own letters, so a new subject needs no code change —
# the map only exists because "k8s" reads better than "KUB" and "bash" is
# conventionally SH.
TAG_PREFIXES = {
    "linux": "LNX", "networking": "NET", "docker": "DKR", "kubernetes": "K8S",
    "security": "SEC", "git": "GIT", "bash": "SH", "scripting": "SH",
    "python": "PY", "javascript": "JS", "java": "JAV", "sql": "SQL",
    "aws": "AWS", "gcp": "GCP", "azure": "AZ", "cloud": "CLD", "terraform": "TF",
    "ci-cd": "CI", "cicd": "CI", "dsa": "DSA", "english": "ENG",
    "windows": "WIN", "dns": "DNS", "http": "HTTP", "iam": "IAM",
    "systemd": "SYS", "permissions": "PERM", "strings": "STR",
}

# What the question is, which is the part an admin sorts and searches by.
TYPE_PREFIXES = {
    "mcq": "MCQ", "msq": "MSQ", "short": "SHT",
    "practical": "LAB", "programming": "PRG",
}


def tag_prefix(tags: list[str] | None) -> str:
    """The subject part of a code, from the tag the author led with."""
    first = next((t.strip().lower() for t in (tags or []) if t.strip()), "")
    if not first:
        return ""
    if first in TAG_PREFIXES:
        return TAG_PREFIXES[first]
    letters = "".join(c for c in first if c.isalnum()).upper()
    return letters[:4]


def code_prefix(tags: list[str] | None, qtype: str = "",
                subject_prefix: str | None = None) -> str:
    """`MCQ-LNX`: what the question is, then what it is about.

    Type leads because that is how the bank is read — an admin looking for
    another multiple choice question scans a column of MCQ codes — and the
    subject follows so the code still says what the question covers.

    The subject decides it when there is one. It used to be the first tag the
    author happened to type, which made MCQ-PERM-0001 and MCQ-LNX-0001 the same
    kind of question labelled differently by accident. The tag is still the
    fallback, because a bank built before subjects existed has codes that were
    derived that way and they must keep working.
    """
    kind = TYPE_PREFIXES.get((qtype or "").lower(), "Q")
    subject = (subject_prefix or "").strip().upper() or tag_prefix(tags)
    return f"{kind}-{subject}" if subject else kind


def question_code(db: Session, tags: list[str] | None, qtype: str = "",
                  subject_prefix: str | None = None) -> str:
    """A readable code derived from what the question is and what it covers.

    Codes are read aloud in review meetings and typed into search boxes, so they
    say something: MCQ-LNX-0042 rather than a number.
    """
    from app.models import Question

    prefix = code_prefix(tags, qtype, subject_prefix)
    existing = db.scalars(
        select(Question.code).where(Question.code.like(f"{prefix}-%"))
    ).all()
    highest = 0
    for code in existing:
        tail = code.rsplit("-", 1)[-1]
        if tail.isdigit() and code[: -len(tail) - 1] == prefix:
            highest = max(highest, int(tail))

    # Loop rather than trusting the count: a code can be typed by hand, and the
    # unique index is the thing that actually decides.
    for n in range(highest + 1, highest + 200):
        candidate = f"{prefix}-{n:04d}"
        if not db.scalar(select(Question).where(Question.code == candidate)):
            return candidate
    raise RuntimeError(f"could not allocate a question code for {prefix}")
