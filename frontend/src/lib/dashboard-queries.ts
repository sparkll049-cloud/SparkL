import { createClient } from "@/utils/supabase/client";

export interface DashboardSummary {
  profile: {
    full_name: string | null;
    phone: string | null;
    is_admin: boolean;
    admin_role?: string | null;
    institution: { name: string } | null;
    department: { name: string } | null;
    level: { name: string } | null;
    study_mode: { name: string } | null;
    courses?: Array<{ id: string; name: string }>;
    streak?: number;
    xp?: number;
  };
  recent_questions: Array<{
    id: string;
    title: string;
    year: number | null;
    created_at: string;
    course: { name: string } | null;
    views?: number;
  }>;
  stats: { questions_in_courses: number; my_uploads: number };
}

export interface DashboardSubscription {
  is_paid: boolean;
  is_trial: boolean;
  effective_plan: string;
  expires_at: string | null;
  trial_days_left?: number;
}

type SupabaseBrowserClient = ReturnType<typeof createClient>;

async function getDashboardApi<T>(
  supabase: SupabaseBrowserClient,
  path: string,
): Promise<T> {
  const { data: { session } } = await supabase.auth.getSession();
  if (!session) throw new Error("SESSION_EXPIRED");

  const base = process.env.NEXT_PUBLIC_API_URL;
  if (!base) throw new Error("SparkL API URL is not configured.");

  const response = await fetch(`${base.replace(/\/$/, "")}${path}`, {
    headers: { Authorization: `Bearer ${session.access_token}` },
  });
  if (response.status === 401) throw new Error("SESSION_EXPIRED");
  if (!response.ok) throw new Error(`SparkL API request failed (${response.status}).`);
  return response.json() as Promise<T>;
}

export function fetchDashboardSummary(supabase: SupabaseBrowserClient) {
  return getDashboardApi<DashboardSummary>(supabase, "/api/dashboard/summary");
}

export async function fetchDashboardAvatar(
  supabase: SupabaseBrowserClient,
): Promise<string | null> {
  const result = await getDashboardApi<{ avatar_url?: string | null }>(supabase, "/api/avatar/me");
  return result.avatar_url ?? null;
}

export function fetchDashboardSubscription(supabase: SupabaseBrowserClient) {
  return getDashboardApi<DashboardSubscription>(supabase, "/api/payments/subscription/status");
}
