"""Candidate documents: CVs, marksheets, ID photographs.

Everything here treats the file as hostile. A candidate chooses the bytes and
the name, so neither is trusted: the type is decided by looking at the first
few bytes rather than by believing the browser, the name on disk is generated
here, and the file is written to a directory no web server serves.
"""

from __future__ import annotations

import hashlib
import os
import secrets
from pathlib import Path

from app.config import settings

# What a hiring team actually needs to read, and nothing that a browser will
# execute. No SVG: it is a script container wearing an image's extension.
ALLOWED = {
    "application/pdf": (b"%PDF-", ".pdf"),
    "image/png": (b"\x89PNG\r\n\x1a\n", ".png"),
    "image/jpeg": (b"\xff\xd8\xff", ".jpg"),
    "image/webp": (b"RIFF", ".webp"),
}

EXTENSIONS = {mime: ext for mime, (_, ext) in ALLOWED.items()}


class RejectedUpload(Exception):
    """The file is not something we will store."""


def sniff(data: bytes) -> str:
    """The media type the bytes actually are.

    The browser's Content-Type is a claim by the candidate's machine. A .pdf
    that begins with <!DOCTYPE html> is not a PDF, and serving it back as one
    later is how a document viewer becomes a cross-site scripting hole.
    """
    for mime, (magic, _) in ALLOWED.items():
        if data.startswith(magic):
            # WEBP is RIFF....WEBP; RIFF alone is also WAV and AVI.
            if mime == "image/webp" and data[8:12] != b"WEBP":
                continue
            return mime
    raise RejectedUpload("Only PDF, PNG, JPEG and WebP files can be uploaded")


def root(kind: str = "documents") -> Path:
    """Where a kind of upload lives.

    Separate directories because the sweeper's rule is "a file with no row is
    orphaned", and it only knows about one table. Question pictures sharing the
    candidate documents' directory meant the sweeper deleted every picture in
    the bank, quietly, the next time it ran.
    """
    path = Path(settings.upload_dir) / kind if kind != "documents" else Path(settings.upload_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def store(data: bytes, kind: str = "documents") -> tuple[str, str, str]:
    """Write the bytes and return (stored_name, media type, sha256)."""
    limit = settings.upload_max_mb * 1024 * 1024
    if not data:
        raise RejectedUpload("That file is empty")
    if len(data) > limit:
        raise RejectedUpload(f"Files must be {settings.upload_max_mb} MB or smaller")

    media_type = sniff(data)
    digest = hashlib.sha256(data).hexdigest()
    stored = f"{secrets.token_hex(16)}{EXTENSIONS[media_type]}"

    target = root(kind) / stored
    # Written then moved, so a reader can never see a half-written file, and
    # opened with O_EXCL so a generated name can never overwrite anything.
    tmp = target.with_suffix(target.suffix + ".part")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    tmp.rename(target)
    return stored, media_type, digest


def path_for(stored_name: str, kind: str = "documents") -> Path:
    """The file on disk, refusing anything that is not a plain name.

    stored_name comes from our own database, but a path check costs nothing and
    a traversal here would read the application's own secrets.
    """
    if "/" in stored_name or "\\" in stored_name or stored_name.startswith("."):
        raise RejectedUpload("bad stored name")
    target = (root(kind) / stored_name).resolve()
    if target.parent != root(kind).resolve():
        raise RejectedUpload("bad stored name")
    return target


def remove(stored_name: str, kind: str = "documents") -> None:
    try:
        path_for(stored_name, kind).unlink(missing_ok=True)
    except RejectedUpload:
        pass
