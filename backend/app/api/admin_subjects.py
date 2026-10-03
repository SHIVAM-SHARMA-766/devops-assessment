"""Admin: subjects, bulk edits to the bank, and tag housekeeping.

Three things that only matter once a bank is big enough to be unmanageable by
hand, which is the size every bank reaches.

**Subjects** are the level above tags. Tags say what a question covers;
a subject says which body of knowledge it belongs to. They are rows rather than
an enum, because the reason this bank dropped fixed modules was that any list
picked on day one is outgrown.

**Bulk edits** exist because the alternative to "assign 500 questions a subject"
is nobody assigning any. Everything here is the same operation the single-item
routes perform, applied to a list, and recorded once in the audit log with the
ids it touched.

**Tag housekeeping** because a vocabulary with no rename is a vocabulary that
splits: `cicd` and `ci-cd` are two tags, two filter rows and two halves of a
subject, and the only thing that created them was a typo.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, require_admin
from app.core import audit
from app.db import get_db
from app.models import ExamQuestion, Question, Subject, User
from app.schemas import BulkQuestionIn, SubjectIn, SubjectOut, TagRenameIn

router = APIRouter(prefix="/admin", tags=["admin:subjects"])

# How many questions one call may touch. High enough to re-file a whole bank in
# one go, low enough that a mistake is not unbounded.
BULK_LIMIT = 1000


def _derive_prefix(name: str) -> str:
    """DEV OPS -> DVO. Only used when an admin does not give one."""
    letters = re.sub(r"[^A-Za-z0-9]", "", name).upper()
    return letters[:3] or "SUB"


def _out(subject: Subject, counts: dict[int, int]) -> dict:
    return {
        "id": subject.id, "name": subject.name, "prefix": subject.prefix,
        "description": subject.description, "position": subject.position,
        "is_active": subject.is_active, "default_marks": subject.default_marks,
        "default_negative_percent": subject.default_negative_percent,
        "questions": counts.get(subject.id, 0),
    }


def _counts(db: Session) -> dict[int, int]:
    rows = db.execute(
        select(Question.subject_id, func.count())
        .where(Question.subject_id.is_not(None), Question.is_active.is_(True))
        .group_by(Question.subject_id)).all()
    return {sid: n for sid, n in rows}


@router.get("/subjects", response_model=list[SubjectOut])
def list_subjects(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    counts = _counts(db)
    subjects = db.scalars(select(Subject).order_by(Subject.position, Subject.name)).all()
    return [_out(s, counts) for s in subjects]


@router.post("/subjects", response_model=SubjectOut, status_code=status.HTTP_201_CREATED)
def create_subject(body: SubjectIn, request: Request,
                   db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    name = body.name.strip()
    if db.scalar(select(Subject).where(func.lower(Subject.name) == name.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, f"There is already a subject called {name}")
    subject = Subject(
        name=name, prefix=(body.prefix.strip().upper() or _derive_prefix(name))[:8],
        description=body.description.strip(), position=body.position,
        is_active=body.is_active, default_marks=body.default_marks,
        default_negative_percent=body.default_negative_percent)
    db.add(subject)
    db.commit()
    db.refresh(subject)
    audit.record(db, actor_id=admin.id, action="subject.create", entity="subject",
                 entity_id=subject.id, payload={"name": subject.name},
                 ip=client_ip(request))
    db.commit()
    return _out(subject, _counts(db))


@router.put("/subjects/{subject_id}", response_model=SubjectOut)
def update_subject(subject_id: int, body: SubjectIn, request: Request,
                   db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    subject = db.get(Subject, subject_id)
    if subject is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Subject not found")
    name = body.name.strip()
    clash = db.scalar(select(Subject).where(func.lower(Subject.name) == name.lower(),
                                            Subject.id != subject_id))
    if clash:
        raise HTTPException(status.HTTP_409_CONFLICT, f"There is already a subject called {name}")

    subject.name = name
    subject.description = body.description.strip()
    subject.position = body.position
    subject.is_active = body.is_active
    subject.default_marks = body.default_marks
    subject.default_negative_percent = body.default_negative_percent
    # The prefix is deliberately not changed here even when it is sent: codes
    # that carry it have been read aloud and written down, and renaming a
    # subject must not rewrite the history of what was asked.
    db.commit()
    db.refresh(subject)
    audit.record(db, actor_id=admin.id, action="subject.update", entity="subject",
                 entity_id=subject.id, payload={"name": subject.name},
                 ip=client_ip(request))
    db.commit()
    return _out(subject, _counts(db))


@router.delete("/subjects/{subject_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subject(subject_id: int, request: Request,
                   db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Only an empty one. A subject with questions is retired, not deleted.

    Deleting it would leave its questions unsorted with no record of what they
    had been, which is worse than a subject nobody files anything under.
    """
    subject = db.get(Subject, subject_id)
    if subject is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Subject not found")
    held = db.scalar(select(func.count()).select_from(Question)
                     .where(Question.subject_id == subject_id)) or 0
    if held:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{held} question{'s' if held != 1 else ''} are filed under "
            f"{subject.name}. Move them first, or retire the subject instead.")
    db.delete(subject)
    db.commit()
    audit.record(db, actor_id=admin.id, action="subject.delete", entity="subject",
                 entity_id=subject_id, payload={"name": subject.name}, ip=client_ip(request))
    db.commit()


@router.post("/questions/bulk")
def bulk_edit(body: BulkQuestionIn, request: Request,
              db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """One edit applied to many questions.

    Archiving is the interesting one. The bank has always had `is_active` and a
    filter for it and no way to set it, so "archived" was a state nothing could
    reach — the only way to retire a question was a delete that also removed it
    from every exam it had ever been on, taking the record of what was asked
    with it. Archiving keeps all of that and takes the question out of the
    pickers.
    """
    ids = list(dict.fromkeys(body.question_ids))[:BULK_LIMIT]
    if not ids:
        raise HTTPException(422, "No questions were given")

    questions = db.scalars(select(Question).where(Question.id.in_(ids))).all()
    found = {q.id for q in questions}
    missing = [i for i in ids if i not in found]

    subject_name = None
    if body.action == "assign_subject":
        if body.subject_id is None:
            for q in questions:
                q.subject_id = None
            subject_name = "nothing"
        else:
            subject = db.get(Subject, body.subject_id)
            if subject is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Subject not found")
            for q in questions:
                q.subject_id = subject.id
            subject_name = subject.name

    elif body.action in ("add_tags", "remove_tags"):
        # Deduplicated against each other as well as against what is already
        # there: "Needs-Review" and "needs-review" are one tag, and sending both
        # used to store both.
        tags = list(dict.fromkeys(t.strip().lower() for t in body.tags if t.strip()))
        if not tags:
            raise HTTPException(422, "No tags were given")
        for q in questions:
            current = list(q.tags or [])
            if body.action == "add_tags":
                q.tags = current + [t for t in tags if t not in current]
            else:
                q.tags = [t for t in current if t not in tags]

    elif body.action in ("archive", "restore"):
        wanted = body.action == "restore"
        for q in questions:
            q.is_active = wanted

    else:
        raise HTTPException(422, f"Unknown action {body.action}")

    db.commit()
    audit.record(db, actor_id=admin.id, action=f"questions.bulk.{body.action}",
                 entity="question", entity_id=None,
                 payload={"ids": [q.id for q in questions], "count": len(questions),
                          "tags": body.tags, "subject": subject_name},
                 ip=client_ip(request))
    db.commit()
    return {"changed": len(questions), "missing": missing, "action": body.action}


@router.post("/tags/rename")
def rename_tag(body: TagRenameIn, request: Request,
               db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Rename a tag everywhere, or merge it into another by renaming onto it.

    A vocabulary with no rename splits on the first typo and never heals: cicd
    and ci-cd are two filter rows, two halves of a subject, and no way to tell
    from the bank that they are the same thing.
    """
    source = body.old.strip().lower()
    target = body.new.strip().lower()
    if not source or not target:
        raise HTTPException(422, "Both the old and the new tag are needed")
    if source == target:
        raise HTTPException(422, "Those are the same tag")

    rows = db.scalars(select(Question).where(Question.tags.contains([source]))).all()
    merged = 0
    for q in rows:
        tags = [t for t in (q.tags or []) if t != source]
        if target not in tags:
            # Keep the position the old tag held, so a list an author ordered
            # deliberately is not reshuffled by a rename.
            at = [t.lower() for t in (q.tags or [])].index(source)
            tags.insert(min(at, len(tags)), target)
        else:
            merged += 1
        q.tags = tags
    db.commit()
    audit.record(db, actor_id=admin.id, action="tag.rename", entity="question",
                 entity_id=None,
                 payload={"from": source, "to": target, "questions": len(rows),
                          "already_had_target": merged},
                 ip=client_ip(request))
    db.commit()
    return {"renamed": len(rows), "merged_into_existing": merged,
            "from": source, "to": target}
