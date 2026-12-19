// components/ProfileGuard.tsx
"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { createClient } from "@/utils/supabase/client";
import { getProfileStatus } from "@/utils/profile";

/**
 * Wrap your dashboard layout's children with this.
 * Anyone who is logged in but has an incomplete profile (for example, the
 * existing "Unnamed" accounts) is sent to the completion form.
 */
const CHECK_TIMEOUT_MS = 12_000;

function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T> {
  return new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error("timeout")), ms);
    promise.then(
      (v) => { clearTimeout(t); resolve(v); },
      (e) => { clearTimeout(t); reject(e); }
    );
  });
}

export default function ProfileGuard({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [ready, setReady] = useState(false);
  const [checkError, setCheckError] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    const supabase = createClient();

    (async () => {
      setCheckError(false);
      try {
        const {
          data: { user },
        } = await withTimeout(supabase.auth.getUser(), CHECK_TIMEOUT_MS);

        // Not logged in: let your existing auth protection handle it.
        if (!user) {
          if (!cancelled) setReady(true);
          return;
        }

        const status = await withTimeout(
          getProfileStatus(supabase, user.id),
          CHECK_TIMEOUT_MS
        );
        if (cancelled) return;

        if (!status.complete) {
          router.replace(
            `/auth/complete-profile?next=${encodeURIComponent(pathname || "/dashboard")}`
          );
          return;
        }

        setReady(true);
      } catch (err) {
        // Network error or timeout talking to Supabase/the API — don't leave
        // the user staring at a blank page forever. Show a retry instead.
        if (!cancelled) {
          console.error("ProfileGuard check failed:", err);
          setCheckError(true);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
    // Re-run when the user clicks "Retry" (attempt changes).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempt]);

  if (checkError) {
    return (
      <div className="flex min-h-[50vh] flex-col items-center justify-center gap-3 px-4 text-center">
        <p className="text-sm" style={{ color: "var(--sp-text-2, #888)" }}>
          We couldn&apos;t reach the server. Check your connection and try again.
        </p>
        <button
          onClick={() => { setReady(false); setAttempt((a) => a + 1); }}
          className="rounded-lg border px-4 py-2 text-sm font-semibold"
        >
          Retry
        </button>
      </div>
    );
  }

  if (!ready) return null;
  return <>{children}</>;
}
