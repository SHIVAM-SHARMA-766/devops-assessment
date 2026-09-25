"""Admin: registration forms.

An exam can ask for more than a name and an email. A campus drive wants a roll
number, a passing year and a CV; an internal round wants none of it. Forms are
defined once and attached to whichever exams need them.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import client_ip, require_admin
from app.core import audit
from app.db import get_db
from app.services import uploads
from app.models import (Exam, FieldType, FormField, FormSubmission, RegistrationForm,
                        UploadedFile, User)
from app.schemas import FormIn, FormOut

router = APIRouter(prefix="/admin", tags=["admin:forms"])

KEY = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def _slug(label: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
    return (cleaned or "field")[:64]


def _validate(body: FormIn) -> None:
    if not body.fields:
        raise HTTPException(422, "A form needs at least one field")
    seen: set[str] = set()
    for field in body.fields:
        if not field.label.strip():
            raise HTTPException(422, "Every field needs a label")
        key = field.key or _slug(field.label)
        if not KEY.match(key):
            raise HTTPException(422, f"'{key}' is not a usable field key")
        if key in seen:
            raise HTTPException(422, f"Two fields share the key '{key}'")
        seen.add(key)
        if field.type == FieldType.SELECT.value and len(field.options) < 2:
            raise HTTPException(422, f"'{field.label}' is a choice, so it needs at least two options")


def _apply(form: RegistrationForm, body: FormIn) -> None:
    form.name = body.name.strip()
    form.description = body.description
    form.is_active = body.is_active
    form.fields = [
        FormField(
            key=f.key or _slug(f.label),
            label=f.label.strip(),
            help_text=f.help_text,
            type=FieldType(f.type),
            required=f.required,
            options=[o for o in f.options if o.strip()],
            position=i,
        )
        for i, f in enumerate(body.fields)
    ]


@router.get("/forms", response_model=list[FormOut])
def list_forms(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return db.scalars(
        select(RegistrationForm).options(selectinload(RegistrationForm.fields))
        .order_by(RegistrationForm.id.desc())
    ).all()


@router.get("/forms/{form_id}", response_model=FormOut)
def get_form(form_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    form = db.get(RegistrationForm, form_id)
    if not form:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Form not found")
    return form


@router.post("/forms", response_model=FormOut, status_code=status.HTTP_201_CREATED)
def create_form(body: FormIn, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    _validate(body)
    form = RegistrationForm(created_by_id=admin.id)
    _apply(form, body)
    db.add(form)
    db.commit()
    db.refresh(form)
    audit.record(db, actor_id=admin.id, action="form.create", entity="form",
                 entity_id=form.id, payload={"name": form.name, "fields": len(form.fields)},
                 ip=client_ip(request))
    db.commit()
    return form


@router.put("/forms/{form_id}", response_model=FormOut)
def update_form(form_id: int, body: FormIn, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    form = db.get(RegistrationForm, form_id)
    if not form:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Form not found")
    _validate(body)

    # Submissions keep their own snapshot of the labels, so editing a form does
    # not rewrite what someone already answered — but a form people have
    # already filled in should still be changed knowingly.
    answered = db.scalar(select(FormSubmission).where(FormSubmission.form_id == form_id))
    _apply(form, body)
    db.commit()
    db.refresh(form)
    audit.record(db, actor_id=admin.id, action="form.update", entity="form",
                 entity_id=form.id,
                 payload={"name": form.name, "had_submissions": bool(answered)},
                 ip=client_ip(request))
    db.commit()
    return form


@router.get("/forms/{form_id}/usage")
def form_usage(form_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    exams = db.scalars(select(Exam).where(Exam.form_id == form_id)).all()
    submissions = db.scalars(select(FormSubmission).where(FormSubmission.form_id == form_id)).all()
    return {
        "exams": [{"id": e.id, "title": e.title, "status": e.status.value} for e in exams],
        "submissions": len(submissions),
    }


@router.delete("/forms/{form_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_form(form_id: int, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    form = db.get(RegistrationForm, form_id)
    if not form:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Form not found")
    using = db.scalars(select(Exam).where(Exam.form_id == form_id)).all()
    if using:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{len(using)} exam(s) still ask for this form: "
            + ", ".join(e.title for e in using[:3])
            + ". Detach it from them first.")
    audit.record(db, actor_id=admin.id, action="form.delete", entity="form",
                 entity_id=form.id, payload={"name": form.name}, ip=client_ip(request))
    db.delete(form)
    db.commit()


@router.get("/exams/{exam_id}/candidates/{user_id}/form")
def candidate_form(exam_id: int, user_id: int, db: Session = Depends(get_db),
                   _: User = Depends(require_admin)):
    """What this candidate told us at registration, for this exam.

    Read against the snapshot taken when they submitted, so a form reworded
    afterwards cannot change what their answers appear to say.
    """
    submission = db.scalar(select(FormSubmission).where(
        FormSubmission.exam_id == exam_id, FormSubmission.user_id == user_id))
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Candidate not found")

    base = {
        "candidate": {"id": user.id, "name": user.full_name, "email": user.email,
                      "phone": user.phone, "candidate_id": user.candidate_id},
        "submitted_at": submission.created_at if submission else None,
        "answers": [],
    }
    if submission is None:
        return base

    files = {
        f.id: f for f in db.scalars(
            select(UploadedFile).where(UploadedFile.user_id == user_id,
                                       UploadedFile.exam_id == exam_id)).all()
    }
    for entry in submission.schema_snapshot or []:
        value = (submission.values or {}).get(entry["key"])
        answer = {"key": entry["key"], "label": entry["label"], "type": entry["type"],
                  "value": value, "file": None}
        if entry["type"] == "file" and isinstance(value, int):
            record = files.get(value)
            if record is not None:
                answer["file"] = {
                    "id": record.id, "filename": record.filename,
                    "content_type": record.content_type,
                    "size_bytes": record.size_bytes,
                }
        base["answers"].append(answer)
    return base


@router.get("/files/{file_id}")
def serve_file(file_id: int, download: bool = False, db: Session = Depends(get_db),
               _: User = Depends(require_admin)):
    """Hand a candidate's document to an admin.

    The bytes came from a stranger, so they are served defensively: the media
    type is the one we sniffed at upload rather than anything the candidate
    claimed, sniffing is switched off, and a content policy stops the page
    doing anything but display itself. A PDF viewer that executes what it is
    shown is a way into the console.
    """
    record = db.get(UploadedFile, file_id)
    if record is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    try:
        path = uploads.path_for(record.stored_name)
    except uploads.RejectedUpload:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found") from None
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That file is no longer stored")

    disposition = "attachment" if download else "inline"
    safe = re.sub(r'[^A-Za-z0-9._-]+', "_", record.filename)[:120] or "document"
    return FileResponse(
        path,
        media_type=record.content_type,
        headers={
            "Content-Disposition": f'{disposition}; filename="{safe}"',
            "X-Content-Type-Options": "nosniff",
            # No "sandbox" directive: it also switches off the browser's PDF
            # viewer, and the file has already been proved to be a PDF or an
            # image by its magic bytes — nosniff keeps it that way, so there is
            # no HTML here to execute.
            "Content-Security-Policy": "default-src 'none'; object-src 'none'; "
                                       "img-src 'self'; style-src 'unsafe-inline'; "
                                       "script-src 'none'; frame-ancestors 'self'",
            "Cache-Control": "private, no-store",
        },
    )
