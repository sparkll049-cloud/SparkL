"use client";

import { useEffect, useRef, useState } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import {
  FileText, Search, X, Users, Clock, BookOpen, RefreshCw,
} from "lucide-react";
import { createClient } from "@/utils/supabase/client";

// ── Types ─────────────────────────────────────────────────────────────────────

interface CourseRef {
  id: string | null;
  name: string | null;
  department: string | null;
  institution: string | null;
}

interface RecentUpload {
  id: string;
  title: string;
  year: number | null;
  created_at: string;
  course: CourseRef | null;
}

interface RecentFeedResponse {
  results: RecentUpload[];
  next_cursor: string | null;
}

interface CourseSearchResult {
  id: string;
  name: string;
  department?: string | null;
  institution?: string | null;
}

type SupabaseBrowserClient = ReturnType<typeof createClient>;

// ── API helpers ───────────────────────────────────────────────────────────────

async function fetchRecentUploads(
  supabase: SupabaseBrowserClient,
  courseId: string | null,
  cursor: string | null,
): Promise<RecentFeedResponse> {
  const { data: { session } } = await supabase.auth.getSession();
  if (!session) throw new Error("No session");

  const base = process.env.NEXT_PUBLIC_API_URL;
  if (!base) throw new Error("SparkL API URL is not configured.");

  const params = new URLSearchParams({ limit: "20" });
  if (courseId) params.set("course_id", courseId);
  if (cursor) params.set("cursor", cursor);

  const res = await fetch(`${base.replace(/\/$/, "")}/api/questions/recent?${params}`, {
    headers: { Authorization: `Bearer ${session.access_token}` },
  });
  if (!res.ok) throw new Error("Failed to load recent uploads.");
  return res.json();
}

async function searchCourses(
  supabase: SupabaseBrowserClient,
  term: string,
): Promise<CourseSearchResult[]> {
  const trimmed = term.trim();
  if (trimmed.length < 1) return [];

  const { data: { session } } = await supabase.auth.getSession();
  if (!session) return [];

  const base = process.env.NEXT_PUBLIC_API_URL;
  if (!base) return [];

  const res = await fetch(
    `${base.replace(/\/$/, "")}/api/courses/search?q=${encodeURIComponent(trimmed)}&limit=8`,
    { headers: { Authorization: `Bearer ${session.access_token}` } },
  );
  if (!res.ok) return [];
  const data = await res.json();
  return data.courses ?? [];
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function timeAgo(iso: string): string {
  const diffMs = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diffMs / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 7) return `${days}d ago`;
  return new Date(iso).toLocaleDateString("en-NG", { day: "numeric", month: "short" });
}

const PALETTE = ["#6366F1", "#0EA5E9", "#8B5CF6", "#10B981", "#F59E0B", "#EF4444"];

function useDebounced<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(t);
  }, [value, delayMs]);
  return debounced;
}

// ── Course filter combobox ───────────────────────────────────────────────────

function CourseFilter({
  selected, onSelect,
}: {
  selected: CourseSearchResult | null;
  onSelect: (course: CourseSearchResult | null) => void;
}) {
  const supabase = createClient();
  const [term, setTerm] = useState("");
  const [open, setOpen] = useState(false);
  const debouncedTerm = useDebounced(term, 300);
  const boxRef = useRef<HTMLDivElement>(null);

  const { data: options = [], isFetching } = useQuery({
    queryKey: ["course-search", debouncedTerm],
    queryFn: () => searchCourses(supabase, debouncedTerm),
    enabled: debouncedTerm.trim().length > 0,
    staleTime: 30_000,
  });

  useEffect(() => {
    function onClickOutside(e: MouseEvent) {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  if (selected) {
    return (
      <div className="flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-semibold"
        style={{ background: "var(--sp-bg-card)", borderColor: "var(--sp-border)", color: "var(--sp-text)" }}>
        <BookOpen className="h-3.5 w-3.5 text-indigo-500" />
        <span className="max-w-[220px] truncate">{selected.name}</span>
        <button onClick={() => { onSelect(null); setTerm(""); }} className="opacity-60 hover:opacity-100">
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
    );
  }

  return (
    <div ref={boxRef} className="relative w-full max-w-sm">
      <div className="flex items-center gap-2 rounded-full border px-3.5 py-2"
        style={{ background: "var(--sp-bg-card)", borderColor: "var(--sp-border)" }}>
        <Search className="h-4 w-4 shrink-0" style={{ color: "var(--sp-text-3)" }} />
        <input
          value={term}
          onChange={(e) => { setTerm(e.target.value); setOpen(true); }}
          onFocus={() => setOpen(true)}
          placeholder="Filter by course (any department)"
          className="w-full bg-transparent text-xs font-medium outline-none"
          style={{ color: "var(--sp-text)" }}
        />
      </div>
      {open && debouncedTerm.trim().length > 0 && (
        <div className="absolute z-10 mt-1.5 w-full overflow-hidden rounded-xl border shadow-lg"
          style={{ background: "var(--sp-bg-card)", borderColor: "var(--sp-border)" }}>
          {isFetching ? (
            <div className="px-3.5 py-3 text-xs" style={{ color: "var(--sp-text-3)" }}>Searching…</div>
          ) : options.length === 0 ? (
            <div className="px-3.5 py-3 text-xs" style={{ color: "var(--sp-text-3)" }}>No courses match.</div>
          ) : (
            options.map((c) => (
              <button
                key={c.id}
                onClick={() => { onSelect(c); setOpen(false); }}
                className="block w-full px-3.5 py-2.5 text-left text-xs transition hover:bg-indigo-500/10"
              >
                <p className="font-semibold" style={{ color: "var(--sp-text)" }}>{c.name}</p>
                {(c.department || c.institution) && (
                  <p className="text-[10px]" style={{ color: "var(--sp-text-3)" }}>
                    {[c.department, c.institution].filter(Boolean).join(" · ")}
                  </p>
                )}
              </button>
            ))
          )}
        </div>
      )}
    </div>
  );
}

// ── Upload card ───────────────────────────────────────────────────────────────

function UploadCard({ item, index }: { item: RecentUpload; index: number }) {
  const accent = PALETTE[index % PALETTE.length];
  const course = item.course;
  return (
    <Link href={`/questions/${item.id}`}
      className="group block rounded-xl border p-3.5 transition-all hover:border-indigo-500/30 hover:shadow-md"
      style={{ background: "var(--sp-bg-card)", borderColor: "var(--sp-border)" }}>
      <div className="flex items-start gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl text-white"
          style={{ background: accent, boxShadow: `0 3px 10px ${accent}35` }}>
          <FileText className="h-4.5 w-4.5" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="mb-1 flex flex-wrap items-center gap-1.5">
            <span className="rounded px-1.5 py-0.5 text-[8px] font-black uppercase tracking-wider"
              style={{ background: `${accent}18`, color: accent }}>
              Past question
            </span>
            <span className="flex items-center gap-1 text-[10px]" style={{ color: "var(--sp-text-3)" }}>
              <Clock className="h-2.5 w-2.5" /> {timeAgo(item.created_at)}
            </span>
          </div>
          <p className="truncate text-sm font-semibold" style={{ color: "var(--sp-text)" }}>
            {item.title}
          </p>
          <p className="mt-0.5 truncate text-[11px]" style={{ color: "var(--sp-text-3)" }}>
            {course?.name ?? "Unknown course"}
            {item.year ? ` · ${item.year}` : ""}
            {course?.institution ? ` · ${course.institution}` : ""}
          </p>
        </div>
      </div>
    </Link>
  );
}

// ── States ────────────────────────────────────────────────────────────────────

function PageSkeleton() {
  return (
    <div className="mx-auto max-w-3xl space-y-3 px-4 py-8">
      <div className="sp-bone h-7 w-48 rounded-xl" />
      <div className="sp-bone h-4 w-80 rounded-xl" />
      <div className="sp-bone mt-4 h-10 w-full max-w-sm rounded-full" />
      <div className="mt-4 space-y-2.5">
        {[...Array(6)].map((_, i) => <div key={i} className="sp-bone h-20 rounded-xl" />)}
      </div>
    </div>
  );
}

function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-4 px-4 text-center">
      <p className="text-sm font-bold" style={{ color: "var(--sp-text-2)" }}>{message}</p>
      <button onClick={onRetry}
        className="flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-xs font-bold text-white hover:bg-indigo-500">
        <RefreshCw className="h-3.5 w-3.5" /> Reload
      </button>
    </div>
  );
}

function EmptyState() {
  return (
    <div className="flex flex-col items-center gap-2 rounded-2xl border border-dashed py-14 text-center"
      style={{ borderColor: "var(--sp-border)" }}>
      <Users className="h-6 w-6" style={{ color: "var(--sp-text-3)" }} />
      <p className="text-sm font-semibold" style={{ color: "var(--sp-text-2)" }}>
        Nothing uploaded here yet
      </p>
      <p className="max-w-xs text-xs" style={{ color: "var(--sp-text-3)" }}>
        Be the first to upload a past question for this course.
      </p>
      <Link href="/dashboard/upload"
        className="mt-1 rounded-full bg-indigo-600 px-4 py-2 text-xs font-bold text-white hover:bg-indigo-500">
        Upload a paper
      </Link>
    </div>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────

export default function DiscoverPage() {
  const supabase = createClient();
  const [selectedCourse, setSelectedCourse] = useState<CourseSearchResult | null>(null);

  const {
    data, isLoading, error, refetch,
    fetchNextPage, hasNextPage, isFetchingNextPage,
  } = useInfiniteQuery({
    queryKey: ["recent-uploads", selectedCourse?.id ?? null],
    queryFn: ({ pageParam }) => fetchRecentUploads(supabase, selectedCourse?.id ?? null, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.next_cursor,
    staleTime: 30_000,
  });

  const items = data?.pages.flatMap((p) => p.results) ?? [];

  if (isLoading) return <PageSkeleton />;
  if (error) return (
    <ErrorState
      message={error instanceof Error ? error.message : "Something went wrong."}
      onRetry={() => refetch()}
    />
  );

  return (
    <div className="min-h-screen" style={{ background: "var(--sp-bg)" }}>
      <div className="mx-auto max-w-3xl space-y-5 px-4 py-6 lg:px-6 lg:py-8">
        <div>
          <h1 className="text-xl font-black" style={{ color: "var(--sp-text)" }}>Discover</h1>
          <p className="mt-1 text-xs" style={{ color: "var(--sp-text-3)" }}>
            Recently uploaded past questions from every course on SparkL — not just your own.
          </p>
        </div>

        <CourseFilter selected={selectedCourse} onSelect={setSelectedCourse} />

        {items.length === 0 ? (
          <EmptyState />
        ) : (
          <div className="space-y-2.5">
            {items.map((item, i) => <UploadCard key={item.id} item={item} index={i} />)}
          </div>
        )}

        {hasNextPage && (
          <div className="flex justify-center pt-2">
            <button
              onClick={() => fetchNextPage()}
              disabled={isFetchingNextPage}
              className="rounded-full border px-5 py-2 text-xs font-bold transition hover:bg-indigo-500/10 disabled:opacity-50"
              style={{ borderColor: "var(--sp-border)", color: "var(--sp-text)" }}
            >
              {isFetchingNextPage ? "Loading…" : "Load more"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
