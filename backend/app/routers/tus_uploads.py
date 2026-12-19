# app/routers/tus_uploads.py
"""
Minimal tus (https://tus.io) resumable-upload protocol, implemented inside
the existing FastAPI service — no separate tusd server, no new Render
instance, no extra hosting cost.

How it works:
  1. POST   /api/tus/uploads        -> creates an upload "slot", returns its id
  2. PATCH  /api/tus/uploads/{id}   -> appends one chunk at a given byte offset
  3. HEAD   /api/tus/uploads/{id}   -> reports how many bytes have arrived so far
       (the client calls this after a dropped connection to know where to resume)
  4. When the last chunk lands, the file is finalized through the exact same
     finalize_upload() path as the normal /api/upload endpoint — one B2 write,
     one DB insert, same as before. Nothing is written to B2 until the file
     is complete, so a dropped upload never leaves partial files in storage.

Chunks are held in a temp file on local disk while the upload is in progress.
This is a single-instance implementation: if the Render instance restarts
mid-upload, that one in-progress upload is lost (same as today) — but it
costs nothing extra to run, and a finished upload behaves identically to
the current flow.
"""

from __future__ import annotations

import os
import tempfile
import time
import uuid
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from fastapi.concurrency import run_in_threadpool

from app.auth import verify_supabase_user
from app.routers.uploads import (
    MAX_UPLOAD_BYTES,
    finalize_upload,
    validate_upload_fields,
)

router = APIRouter(prefix="/api/tus/uploads", tags=["Resumable Upload (tus)"])

TUS_VERSION = "1.0.0"
TEMP_DIR = os.path.join(tempfile.gettempdir(), "sparkl_tus")
os.makedirs(TEMP_DIR, exist_ok=True)

# In-memory registry of in-progress uploads. Fine for a single Render
# instance; an upload lost on restart is a no-op cost (nothing was ever
# written to B2 or the DB for it).
_UPLOADS: dict[str, dict] = {}
_MAX_AGE_SECONDS = 2 * 60 * 60  # abandoned slots are cleaned up after 2h


async def get_current_user_id(authorization: Optional[str] = Header(None)) -> UUID:
    user = await verify_supabase_user(authorization)
    return UUID(user.id)


def _cleanup_stale() -> None:
    cutoff = time.time() - _MAX_AGE_SECONDS
    for uid, meta in list(_UPLOADS.items()):
        if meta["created_at"] < cutoff:
            try:
                os.remove(meta["path"])
            except OSError:
                pass
            _UPLOADS.pop(uid, None)


def _get_upload_or_404(upload_id: str, user_id: UUID) -> dict:
    meta = _UPLOADS.get(upload_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Upload not found or expired.")
    if meta["user_id"] != str(user_id):
        raise HTTPException(status_code=403, detail="Not your upload.")
    return meta


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_upload(
    request: Request,
    response: Response,
    user_id: UUID = Depends(get_current_user_id),
):
    """Creates a new resumable upload slot. Expects a JSON body with the same
    fields the normal upload form sends, plus `upload_length` (total file
    size in bytes)."""
    _cleanup_stale()

    body = await request.json()
    title                = body.get("title", "")
    year                 = body.get("year")
    course_id            = body.get("course_id", "")
    semester_id          = body.get("semester_id")
    level_id             = body.get("level_id")
    declaration_accepted = bool(body.get("declaration_accepted"))
    upload_length        = body.get("upload_length")

    if not isinstance(upload_length, int) or upload_length <= 0:
        raise HTTPException(status_code=400, detail="upload_length is required.")
    if upload_length > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Max size is {MAX_UPLOAD_BYTES // (1024 * 1024)}MB.",
        )

    title, year = validate_upload_fields(
        title, year, course_id, semester_id, level_id, declaration_accepted
    )

    upload_id = uuid.uuid4().hex
    path = os.path.join(TEMP_DIR, upload_id)
    open(path, "wb").close()  # create empty file

    _UPLOADS[upload_id] = {
        "path":          path,
        "user_id":       str(user_id),
        "upload_length": upload_length,
        "offset":        0,
        "title":         title,
        "year":          year,
        "course_id":     course_id,
        "semester_id":   semester_id,
        "level_id":      level_id,
        "created_at":    time.time(),
    }

    response.headers["Location"]      = f"/api/tus/uploads/{upload_id}"
    response.headers["Tus-Resumable"] = TUS_VERSION
    return {"upload_id": upload_id}


@router.head("/{upload_id}")
async def get_upload_offset(
    upload_id: str,
    response: Response,
    user_id: UUID = Depends(get_current_user_id),
):
    """Tells the client how many bytes have already been received, so after
    a dropped connection it can resume from here instead of restarting."""
    meta = _get_upload_or_404(upload_id, user_id)
    response.headers["Upload-Offset"]   = str(meta["offset"])
    response.headers["Upload-Length"]   = str(meta["upload_length"])
    response.headers["Tus-Resumable"]   = TUS_VERSION
    response.headers["Cache-Control"]   = "no-store"
    return Response(status_code=200)


@router.patch("/{upload_id}")
async def write_chunk(
    upload_id: str,
    request: Request,
    response: Response,
    upload_offset: int = Header(..., alias="Upload-Offset"),
    user_id: UUID = Depends(get_current_user_id),
):
    """Appends one chunk at the given offset. If this chunk completes the
    file, finalizes it through the normal upload path (one B2 write, one DB
    insert — same as a direct upload)."""
    meta = _get_upload_or_404(upload_id, user_id)

    if upload_offset != meta["offset"]:
        # Client's view of progress is out of sync with the server's —
        # tell it the real offset so it can realign instead of corrupting the file.
        response.headers["Upload-Offset"] = str(meta["offset"])
        raise HTTPException(status_code=409, detail="Offset mismatch; resync and retry.")

    chunk = await request.body()
    if not chunk:
        raise HTTPException(status_code=400, detail="Empty chunk.")

    new_offset = meta["offset"] + len(chunk)
    if new_offset > meta["upload_length"]:
        raise HTTPException(status_code=400, detail="Chunk exceeds declared upload length.")

    def _append():
        with open(meta["path"], "ab") as f:
            f.write(chunk)

    await run_in_threadpool(_append)
    meta["offset"] = new_offset

    if new_offset < meta["upload_length"]:
        response.headers["Upload-Offset"] = str(new_offset)
        response.headers["Tus-Resumable"] = TUS_VERSION
        return Response(status_code=204)

    # Upload complete — finalize exactly like a direct multipart upload.
    def _read_all() -> bytes:
        with open(meta["path"], "rb") as f:
            return f.read()

    file_bytes = await run_in_threadpool(_read_all)

    try:
        inserted = await finalize_upload(
            file_bytes=file_bytes,
            title=meta["title"],
            year=meta["year"],
            course_id=meta["course_id"],
            semester_id=meta["semester_id"],
            level_id=meta["level_id"],
            user_id=user_id,
        )
    finally:
        try:
            os.remove(meta["path"])
        except OSError:
            pass
        _UPLOADS.pop(upload_id, None)

    response.headers["Upload-Offset"] = str(new_offset)
    response.headers["Tus-Resumable"] = TUS_VERSION
    response.headers["X-Upload-Result"] = "complete"
    return inserted
