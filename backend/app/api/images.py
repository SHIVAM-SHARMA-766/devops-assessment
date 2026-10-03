"""Pictures a question refers to.

Half a DevOps question is a screenshot — command output, a diagram, a broken
config — and until now it had to be described in words or pasted as text, which
is not the same question.

Two audiences, two rules. An administrator uploads; anybody signed in can read,
because the candidate sitting the question needs to see the picture in it. Not
public: an exam's contents are not something to hand out to whoever asks.

The bytes are treated exactly as a candidate's document is. The type comes from
looking at the first few bytes rather than believing the browser, the name on
disk is generated here, and no SVG — it is a script container wearing an
image's extension.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, require_admin
from app.core import audit
from app.db import get_db
from app.models import QuestionImage, User
from app.services import uploads

router = APIRouter(tags=["images"])

# Only what a browser renders as a picture. The document upload also takes PDF;
# a PDF inside a question body is a different thing and is not one of these.
PICTURES = {"image/png", "image/jpeg", "image/webp"}

# Their own directory under the upload root. The sweeper that tidies candidate
# documents deletes any file there with no row behind it, and it only knows
# about one table — sharing a directory meant it deleted the whole bank's
# pictures the next time it ran.
IMAGES = "question-images"


@router.post("/admin/questions/images", status_code=status.HTTP_201_CREATED)
async def upload_image(
    request: Request, file: UploadFile = File(...), alt: str = Form(default=""),
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    """Store a picture and hand back the markdown that shows it."""
    data = await file.read()
    try:
        media_type = uploads.sniff(data)
        if media_type not in PICTURES:
            raise uploads.RejectedUpload("Only PNG, JPEG and WebP pictures can go in a question")
        stored, media_type, digest = uploads.store(data, kind=IMAGES)
    except uploads.RejectedUpload as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None

    # The same screenshot pasted into four questions is one file. Cheap to
    # check, and it keeps the directory honest.
    existing = db.scalar(select(QuestionImage).where(QuestionImage.sha256 == digest))
    if existing:
        try:
            there = uploads.path_for(existing.stored_name, kind=IMAGES).exists()
        except uploads.RejectedUpload:
            there = False
        if there:
            uploads.remove(stored, kind=IMAGES)
            return _out(existing)
        # The row outlived its file. Re-uploading the same picture is the
        # moment to put it back rather than hand out a reference to nothing.
        existing.stored_name = stored
        existing.media_type = media_type
        existing.byte_size = len(data)
        db.commit()
        return _out(existing)

    image = QuestionImage(
        stored_name=stored, media_type=media_type, byte_size=len(data),
        sha256=digest, alt=(alt or file.filename or "")[:255], uploaded_by_id=admin.id)
    db.add(image)
    db.commit()
    db.refresh(image)
    audit.record(db, actor_id=admin.id, action="image.upload", entity="image",
                 entity_id=image.id, payload={"bytes": image.byte_size},
                 ip=client_ip(request))
    db.commit()
    return _out(image)


def _out(image: QuestionImage) -> dict:
    return {
        "id": image.id, "alt": image.alt, "media_type": image.media_type,
        "bytes": image.byte_size,
        "url": f"/api/v1/images/{image.id}",
        # What an author pastes into the question. The renderer accepts this
        # shape and no other, so there is one way to show a picture.
        "markdown": f"![{image.alt or 'image'}](/api/v1/images/{image.id})",
    }


@router.get("/admin/questions/images")
def list_images(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """What has been uploaded, newest first, to use again rather than re-upload."""
    rows = db.scalars(select(QuestionImage).order_by(QuestionImage.id.desc()).limit(200)).all()
    return [_out(image) for image in rows]


@router.get("/images/{image_id}")
def read_image(image_id: int, db: Session = Depends(get_db),
               _: User = Depends(current_user)):
    """The picture itself, to anybody signed in.

    Not admin-only: the candidate reading the question is the person it is for.
    Not public either, because the contents of an exam are not something to
    hand to whoever asks for them.
    """
    image = db.get(QuestionImage, image_id)
    if image is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such image")
    try:
        path = uploads.path_for(image.stored_name, kind=IMAGES)
    except uploads.RejectedUpload:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such image") from None
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such image")

    return FileResponse(
        path, media_type=image.media_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            # It is an image and nothing else: nothing it could contain may
            # load, run or frame anything.
            "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
            "Cache-Control": "private, max-age=3600",
        },
    )


@router.delete("/admin/questions/images/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_image(image_id: int, request: Request,
                 db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Remove a picture.

    Deliberately does not check whether a question still refers to it: the
    reference is inside markdown, and a scan of every question body to answer
    "is this in use" would be a lie the moment somebody typed. A question whose
    picture is gone shows its alt text, which is why alt text is stored.
    """
    image = db.get(QuestionImage, image_id)
    if image is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such image")
    uploads.remove(image.stored_name, kind=IMAGES)
    db.delete(image)
    db.commit()
    audit.record(db, actor_id=admin.id, action="image.delete", entity="image",
                 entity_id=image_id, payload={}, ip=client_ip(request))
    db.commit()
