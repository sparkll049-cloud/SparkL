"use client";

import { useEffect, useState } from "react";
import { Bookmark } from "lucide-react";
import { createClient } from "@/utils/supabase/client";

/**
 * Lets a signed-in student save/unsave a past question so it shows up on
 * their profile's "Bookmarked" tab — a quick way back in without searching
 * again. Purely a saved-reference: opening the bookmark still goes through
 * the normal secure viewer and subscription/page limits, nothing here
 * grants extra access to the file itself.
 */
export default function BookmarkButton({
  questionId,
  size = "md",
}: {
  questionId: string;
  size?: "sm" | "md";
}) {
  const [supabase] = useState(() => createClient());
  const [bookmarked, setBookmarked] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    (async () => {
      const { data: { session } } = await supabase.auth.getSession();
      if (!session || !active) { setLoading(false); return; }
      try {
        const res = await fetch(
          `${process.env.NEXT_PUBLIC_API_URL}/api/bookmarks/${questionId}/status`,
          { headers: { Authorization: `Bearer ${session.access_token}` } },
        );
        if (res.ok && active) {
          const json = await res.json();
          setBookmarked(Boolean(json.bookmarked));
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => { active = false; };
  }, [questionId, supabase]);

  async function toggle() {
    if (busy) return;
    setBusy(true);
    const prev = bookmarked;
    setBookmarked(!prev); // optimistic
    try {
      const { data: { session } } = await supabase.auth.getSession();
      if (!session) { setBookmarked(prev); return; }
      const res = await fetch(
        `${process.env.NEXT_PUBLIC_API_URL}/api/bookmarks/${questionId}`,
        {
          method: prev ? "DELETE" : "POST",
          headers: { Authorization: `Bearer ${session.access_token}` },
        },
      );
      if (!res.ok) setBookmarked(prev); // revert on failure
    } catch {
      setBookmarked(prev);
    } finally {
      setBusy(false);
    }
  }

  const dim = size === "sm" ? "h-8 w-8" : "h-9 w-9";
  const icon = size === "sm" ? 14 : 16;

  return (
    <button
      type="button"
      onClick={toggle}
      disabled={loading || busy}
      aria-pressed={bookmarked}
      aria-label={bookmarked ? "Remove bookmark" : "Bookmark this past question"}
      title={bookmarked ? "Bookmarked — tap to remove" : "Bookmark for later"}
      className={`flex ${dim} shrink-0 items-center justify-center rounded-xl border transition disabled:opacity-50`}
      style={{
        borderColor: bookmarked ? "rgba(99,102,241,0.4)" : "var(--sp-border)",
        background: bookmarked ? "rgba(99,102,241,0.12)" : "var(--sp-bg)",
      }}
    >
      <Bookmark
        size={icon}
        className={bookmarked ? "text-indigo-500" : ""}
        style={{ color: bookmarked ? undefined : "var(--sp-text-3)" }}
        fill={bookmarked ? "currentColor" : "none"}
      />
    </button>
  );
}
