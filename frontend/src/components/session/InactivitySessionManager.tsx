"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { createClient } from "@/utils/supabase/client";

const IDLE_TIMEOUT_MS = 60 * 60 * 1000;
const WARNING_BEFORE_MS = 60 * 1000;
const ACTIVITY_STORAGE_KEY = "sp_last_active";
const DEVICE_STORAGE_KEY = "sp_device_id";
const ACTIVITY_THROTTLE_MS = 5_000;

/**
 * Global idle-session manager. Activity is shared between tabs with localStorage,
 * survives browser restarts, and is also sent to the FastAPI backend as a hint
 * so stale browser requests can be rejected server-side.
 */
export default function InactivitySessionManager({
  children,
}: {
  children: React.ReactNode;
}) {
  const router = useRouter();
  const [supabase] = useState(() => createClient());
  const [showWarning, setShowWarning] = useState(false);
  const [secondsLeft, setSecondsLeft] = useState(60);
  const sessionActiveRef = useRef(false);
  const logoutStartedRef = useRef(false);
  const lastPersistedRef = useRef(0);

  const expireSession = useCallback(async () => {
    if (logoutStartedRef.current) return;
    logoutStartedRef.current = true;
    sessionActiveRef.current = false;
    setShowWarning(false);
    try {
      // Local scope avoids signing the same student out on their other devices.
      await supabase.auth.signOut({ scope: "local" });
    } finally {
      localStorage.removeItem(ACTIVITY_STORAGE_KEY);
      router.replace("/auth/login?reason=timeout");
    }
  }, [router, supabase]);

  const persistActivity = useCallback((force = false) => {
    if (!sessionActiveRef.current || logoutStartedRef.current) return;

    const now = Date.now();
    const previous = Number(localStorage.getItem(ACTIVITY_STORAGE_KEY) || 0);

    // Do not let an interaction after the deadline revive an expired session.
    if (previous && now - previous >= IDLE_TIMEOUT_MS) {
      void expireSession();
      return;
    }

    if (!force && now - lastPersistedRef.current < ACTIVITY_THROTTLE_MS) return;

    localStorage.setItem(ACTIVITY_STORAGE_KEY, String(now));
    lastPersistedRef.current = now;
    setShowWarning(false);
  }, [expireSession]);

  useEffect(() => {
    let originalFetch: typeof window.fetch | null = null;

    // Keep the existing device identifier header and add the last real activity
    // timestamp to requests sent to the SparkL FastAPI service.
    if (!localStorage.getItem(DEVICE_STORAGE_KEY)) {
      localStorage.setItem(DEVICE_STORAGE_KEY, crypto.randomUUID());
    }

    const apiBase = process.env.NEXT_PUBLIC_API_URL;
    if (apiBase) {
      originalFetch = window.fetch;
      const baseUrl = new URL(apiBase, window.location.origin);

      window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
        const requestUrl = input instanceof Request
          ? input.url
          : input instanceof URL
            ? input.href
            : String(input);

        let isSparkLApiRequest = false;
        try {
          const parsedUrl = new URL(requestUrl, window.location.origin);
          isSparkLApiRequest = parsedUrl.origin === baseUrl.origin &&
            parsedUrl.pathname.startsWith(baseUrl.pathname.replace(/\/$/, ""));
        } catch {
          // Leave malformed or non-HTTP request URLs unchanged.
        }

        if (!isSparkLApiRequest) {
          return originalFetch!(input, init);
        }

        const headers = new Headers(input instanceof Request ? input.headers : undefined);
        new Headers(init?.headers).forEach((value, key) => headers.set(key, value));
        headers.set("X-Device-Id", localStorage.getItem(DEVICE_STORAGE_KEY) || "");

        const lastActivity = localStorage.getItem(ACTIVITY_STORAGE_KEY);
        if (lastActivity) headers.set("X-SparkL-Last-Activity", lastActivity);

        return originalFetch!(input, { ...init, headers });
      };
    }

    const logoutIfExpired = () => {
      if (!sessionActiveRef.current || logoutStartedRef.current) return;
      const lastActivity = Number(localStorage.getItem(ACTIVITY_STORAGE_KEY) || 0);
      if (!lastActivity || Date.now() - lastActivity >= IDLE_TIMEOUT_MS) {
        void expireSession();
        return;
      }
      const remaining = IDLE_TIMEOUT_MS - (Date.now() - lastActivity);
      if (remaining <= WARNING_BEFORE_MS) {
        setSecondsLeft(Math.max(1, Math.ceil(remaining / 1000)));
        setShowWarning(true);
      } else {
        setShowWarning(false);
      }
    };

    const onActivity = () => {
      if (document.visibilityState === "visible") persistActivity();
    };

    const onReturnToPage = () => {
      if (document.visibilityState === "visible" && document.hasFocus()) {
        // Check the old timestamp first; returning after the deadline must not
        // count as activity that renews the expired session.
        const lastActivity = Number(localStorage.getItem(ACTIVITY_STORAGE_KEY) || 0);
        if (sessionActiveRef.current && lastActivity && Date.now() - lastActivity >= IDLE_TIMEOUT_MS) {
          void expireSession();
        } else if (sessionActiveRef.current) {
          persistActivity(true);
        }
      }
    };

    const onStorage = (event: StorageEvent) => {
      if (event.key === ACTIVITY_STORAGE_KEY) {
        logoutIfExpired();
      }
    };

    const events: Array<keyof DocumentEventMap> = [
      "pointerdown", "pointermove", "keydown", "scroll", "touchstart", "input", "click",
    ];
    events.forEach((eventName) =>
      document.addEventListener(eventName, onActivity, { passive: true }),
    );
    document.addEventListener("visibilitychange", onReturnToPage);
    window.addEventListener("focus", onReturnToPage);
    window.addEventListener("storage", onStorage);

    const interval = window.setInterval(logoutIfExpired, 1_000);

    const { data: { subscription } } = supabase.auth.onAuthStateChange((event, session) => {
      if (event === "SIGNED_OUT" || !session) {
        sessionActiveRef.current = false;
        logoutStartedRef.current = false;
        localStorage.removeItem(ACTIVITY_STORAGE_KEY);
        setShowWarning(false);
        return;
      }

      sessionActiveRef.current = true;
      const stored = Number(localStorage.getItem(ACTIVITY_STORAGE_KEY) || 0);
      if (event === "SIGNED_IN") {
        const now = Date.now();
        localStorage.setItem(ACTIVITY_STORAGE_KEY, String(now));
        lastPersistedRef.current = now;
        setShowWarning(false);
      } else if (!stored) {
        persistActivity(true);
      } else if (Date.now() - stored >= IDLE_TIMEOUT_MS) {
        // Defer signOut outside the Supabase auth-state callback.
        window.setTimeout(() => void expireSession(), 0);
      }
    });

    return () => {
      subscription.unsubscribe();
      window.clearInterval(interval);
      events.forEach((eventName) => document.removeEventListener(eventName, onActivity));
      document.removeEventListener("visibilitychange", onReturnToPage);
      window.removeEventListener("focus", onReturnToPage);
      window.removeEventListener("storage", onStorage);
      if (originalFetch) window.fetch = originalFetch;
    };
  }, [expireSession, persistActivity, supabase]);

  const stayLoggedIn = () => persistActivity(true);
  const logOutNow = () => void expireSession();

  return (
    <>
      {children}
      {showWarning && (
        <div className="fixed inset-0 z-[10000] flex items-center justify-center bg-black/70 px-4 backdrop-blur-sm">
          <div className="w-full max-w-sm rounded-3xl border p-7 text-center shadow-2xl"
            style={{ background: "var(--sp-bg-card, #fff)", borderColor: "var(--sp-border, #e5e7eb)" }}>
            <h2 className="mb-2 text-base font-extrabold" style={{ color: "var(--sp-text, #111827)" }}>
              Still studying?
            </h2>
            <p className="mb-2 text-sm" style={{ color: "var(--sp-text-3, #6b7280)" }}>
              You will be logged out after one hour of inactivity.
            </p>
            <p className="mb-5 text-sm font-bold tabular-nums" style={{ color: "#d97706" }}>
              Logging out in {secondsLeft}s
            </p>
            <button onClick={stayLoggedIn}
              className="mb-2 w-full rounded-2xl bg-indigo-600 py-3 text-sm font-bold text-white hover:bg-indigo-500">
              Stay logged in
            </button>
            <button onClick={logOutNow}
              className="w-full rounded-2xl py-3 text-xs font-semibold text-gray-500 hover:bg-red-500/10 hover:text-red-500">
              Log out now
            </button>
          </div>
        </div>
      )}
    </>
  );
}
