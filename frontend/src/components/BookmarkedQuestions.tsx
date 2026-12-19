"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Bookmark, FileText, Loader2, X } from "lucide-react";
import { createClient } from "@/utils/supabase/client";

type BookmarkedQuestion = {
  bookmark_id: string;
  id: string;
  title: string;
  year: number | null;
  course?: { id: string; name: string } | null;
  semester?: { id: string; name: string } | null;
};

/**
 * Shown on the student's profile — their saved past questions, so they can
 * jump straight back in instead of searching again. This is the whole
 * point of bookmarking: give students a reason to keep coming back to
 * their own profile on SparkL.
 */
export default function BookmarkedQuestions() {
  const [supabase] = useState(() => createClient());
  const [items, setItems] = useState<BookmarkedQuestion[] | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      const { data: { session } } = await supabase.auth.getSession();
      if (!session) { if (active) setItems([]); return; }
      try {
        const res = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/bookmarks`, {
          headers: { Authorization: `Bearer ${session.access_token}` },
        });
        if (res.ok && active) setItems(await res.json());
        else if (active) setItems([]);
      } catch {
        if (active) setItems([]);
      }
    })();
    return () => { active = false; };
  }, [supabase]);

  async function remove(questionId: string) {
    setRemoving(questionId);
    try {
      const { data: { session } } = await supabase.auth.getSession();
      if (!session) return;
      await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/bookmarks/${questionId}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${session.access_token}` },
      });
      setItems((prev) => (prev ?? []).filter((q) => q.id !== questionId));
    } finally {
      setRemoving(null);
    }
  }

  return (
    <div
      className="mt-6 rounded-2xl border p-5 transition-colors"
      style={{ background: "var(--sp-bg-card)", borderColor: "var(--sp-border)" }}
    >
      <div className="flex items-center gap-2">
        <Bookmark size={15} className="text-indigo-500" />
        <p className="text-sm font-bold" style={{ color: "var(--sp-text)" }}>Bookmarked past questions</p>
      </div>

      {items === null && (
        <div className="mt-4 flex justify-center py-4">
          <Loader2 size={16} className="animate-spin text-slate-500" />
        </div>
      )}

      {items !== null && items.length === 0 && (
        <p className="mt-2 text-xs" style={{ color: "var(--sp-text-3)" }}>
          Tap the bookmark icon on any past question to save it here — no need to search for it again.
        </p>
      )}

      {items !== null && items.length > 0 && (
        <div className="mt-3 space-y-2">
          {items.map((q) => (
            <div
              key={q.bookmark_id}
              className="flex items-center gap-3 rounded-xl border px-3 py-2.5"
              style={{ borderColor: "var(--sp-border)", background: "var(--sp-bg-muted)" }}
            >
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg" style={{ background: "rgba(99,102,241,0.1)" }}>
                <FileText size={14} className="text-indigo-500" />
              </div>
              <Link href={`/questions/${q.id}`} className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold" style={{ color: "var(--sp-text)" }}>{q.title}</p>
                <p className="truncate text-xs" style={{ color: "var(--sp-text-3)" }}>
                  {q.course?.name ?? "—"}{q.semester?.name ? ` · ${q.semester.name}` : ""}{q.year ? ` · ${q.year}` : ""}
                </p>
              </Link>
              <button
                type="button"
                onClick={() => remove(q.id)}
                disabled={removing === q.id}
                aria-label="Remove bookmark"
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg transition hover:bg-red-500/10 disabled:opacity-50"
              >
                {removing === q.id
                  ? <Loader2 size={12} className="animate-spin" style={{ color: "var(--sp-text-3)" }} />
                  : <X size={12} style={{ color: "var(--sp-text-3)" }} />}
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
