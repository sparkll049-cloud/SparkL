"""Shared Supabase authentication helpers for SparkL's FastAPI routes."""
from __future__ import annotations

import time
from threading import Lock
from typing import Any, Optional

import httpx
from fastapi import BackgroundTasks, Header, HTTPException
from fastapi.concurrency import run_in_threadpool

from app.supabase_client import supabase
from app.storage import upload_file

_AVATAR_SYNC_RETRY_SECONDS = 12 * 60 * 60
_avatar_sync_attempts: dict[str, float] = {}
_avatar_sync_lock = Lock()


async def verify_supabase_user(authorization: Optional[str]) -> Any:
    """Verify a Supabase access token without blocking the FastAPI event loop."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid Authorization header",
        )

    token = authorization.removeprefix("Bearer ").strip()
    try:
        response = await run_in_threadpool(supabase.auth.get_user, token)
    except Exception as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token",
        ) from exc

    user = getattr(response, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user


def _should_schedule_avatar_sync(user_id: str) -> bool:
    now = time.monotonic()
    with _avatar_sync_lock:
        last_attempt = _avatar_sync_attempts.get(user_id, 0)
        if now - last_attempt < _AVATAR_SYNC_RETRY_SECONDS:
            return False
        _avatar_sync_attempts[user_id] = now
        return True


async def _sync_google_avatar_if_needed(user_id: str, picture_url: str) -> None:
    """Best-effort avatar sync, deliberately run after the API response."""
    try:
        result = await run_in_threadpool(
            lambda: (
                supabase.table("profiles")
                .select("avatar_key")
                .eq("id", user_id)
                .single()
                .execute()
            )
        )
        if (result.data or {}).get("avatar_key"):
            return

        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(picture_url)
            if response.status_code != 200:
                return
            image_bytes = response.content

        if image_bytes.startswith(b"\xff\xd8\xff"):
            mime_type, ext = "image/jpeg", "jpg"
        elif image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            mime_type, ext = "image/png", "png"
        else:
            return

        storage_key = await run_in_threadpool(
            upload_file,
            file_bytes=image_bytes,
            user_id=f"avatars/{user_id}",
            mime_type=mime_type,
            ext=ext,
        )
        await run_in_threadpool(
            lambda: supabase.table("profiles").update(
                {"avatar_key": storage_key}
            ).eq("id", user_id).execute()
        )
    except Exception:
        # Avatar sync must never block or fail the student's API request.
        return


async def get_current_user(
    background_tasks: BackgroundTasks,
    authorization: Optional[str] = Header(None),
) -> str:
    user = await verify_supabase_user(authorization)
    user_id = str(user.id)

    metadata = getattr(user, "user_metadata", {}) or {}
    picture_url = metadata.get("picture") or metadata.get("avatar_url")
    if picture_url and _should_schedule_avatar_sync(user_id):
        background_tasks.add_task(_sync_google_avatar_if_needed, user_id, picture_url)

    return user_id
