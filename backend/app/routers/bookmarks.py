"""
Bookmarks — lets a student save a past question to their profile and come
back to it later without re-searching. Read-only w.r.t. question content:
this only stores a (user_id, question_id) pairing, it never bypasses the
secure viewer in viewer.py.

Requires a `bookmarks` table (see migration note at bottom of this file).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool

from app.auth import get_current_user
from app.supabase_client import supabase

router = APIRouter(prefix="/api/bookmarks", tags=["Bookmarks"])


@router.get("")
async def list_bookmarks(user_id: str = Depends(get_current_user)):
    res = await run_in_threadpool(
        lambda: (
            supabase.table("bookmarks")
            .select(
                "id, created_at, "
                "past_questions(id, title, year, status, "
                "course:courses(id, name), semester:semesters(id, name))"
            )
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .execute()
        )
    )
    items = [
        {
            "bookmark_id": row["id"],
            "created_at": row["created_at"],
            **(row.get("past_questions") or {}),
        }
        for row in (res.data or [])
        if row.get("past_questions") and row["past_questions"].get("status") == "approved"
    ]
    return items


@router.get("/{question_id}/status")
async def bookmark_status(question_id: str, user_id: str = Depends(get_current_user)):
    res = await run_in_threadpool(
        lambda: (
            supabase.table("bookmarks")
            .select("id")
            .eq("user_id", user_id)
            .eq("question_id", question_id)
            .maybe_single()
            .execute()
        )
    )
    return {"bookmarked": bool(res and res.data)}


@router.post("/{question_id}")
async def add_bookmark(question_id: str, user_id: str = Depends(get_current_user)):
    exists = await run_in_threadpool(
        lambda: (
            supabase.table("past_questions")
            .select("id")
            .eq("id", question_id)
            .eq("status", "approved")
            .maybe_single()
            .execute()
        )
    )
    if not exists or not exists.data:
        raise HTTPException(status_code=404, detail="Question not found.")

    await run_in_threadpool(
        lambda: (
            supabase.table("bookmarks")
            .upsert(
                {"user_id": user_id, "question_id": question_id},
                on_conflict="user_id,question_id",
            )
            .execute()
        )
    )
    return {"bookmarked": True}


@router.delete("/{question_id}")
async def remove_bookmark(question_id: str, user_id: str = Depends(get_current_user)):
    await run_in_threadpool(
        lambda: (
            supabase.table("bookmarks")
            .delete()
            .eq("user_id", user_id)
            .eq("question_id", question_id)
            .execute()
        )
    )
    return {"bookmarked": False}


# ──────────────────────────────────────────────────────────────────────────
# Migration (run once in Supabase SQL editor):
#
# create table if not exists bookmarks (
#   id          uuid primary key default gen_random_uuid(),
#   user_id     uuid not null references auth.users(id) on delete cascade,
#   question_id uuid not null references past_questions(id) on delete cascade,
#   created_at  timestamptz not null default now(),
#   unique (user_id, question_id)
# );
# alter table bookmarks enable row level security;
# create policy "own bookmarks" on bookmarks
#   for all using (auth.uid() = user_id) with check (auth.uid() = user_id);
# ──────────────────────────────────────────────────────────────────────────
