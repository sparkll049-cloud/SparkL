# SparkL performance and session remediation

## Changes included

### One-hour inactivity timeout
- Added a shared session manager at `frontend/src/components/session/InactivitySessionManager.tsx` and mounted it across authenticated route layouts (dashboard, admin, study, community, question viewer, onboarding and profile completion). It is intentionally not mounted on public marketing/auth pages, avoiding extra client-side auth JavaScript there.
- Tracks pointer, keyboard, scroll, touch, input and click activity.
- Stores the last activity time in `localStorage`, so the timeout survives tab closure and browser restarts.
- Shares the activity timestamp between tabs on the same browser origin.
- Shows a 60-second warning before expiry and logs out locally at the one-hour mark.
- Checks expiry on a timer and when the user returns to a hidden tab/window.
- Adds `X-SparkL-Last-Activity` to requests sent to the configured FastAPI origin.
- FastAPI rejects requests that carry a malformed, future-dated or expired activity timestamp.

The API header is a browser-session safeguard, not a substitute for Supabase token verification or a tamper-proof server-side session ledger. Requests from external API clients that omit the optional header retain existing token behaviour.

### Supabase cookie/session handling
- Updated the SSR middleware and server client to use `getAll` / `setAll` cookie adapters.
- Expanded middleware coverage to study, community, question and admin routes, plus profile completion. Public login/signup pages are excluded to avoid unnecessary auth lookups.
- Inactivity logout uses Supabase `scope: "local"` to avoid logging the same account out on other devices.

### Performance work
- Reused dashboard React Query keys for summary, avatar and subscription requests so layout and page share cached requests.
- Removed the duplicate avatar/subscription fetches from the dashboard page.
- Made synchronous dashboard database endpoints regular FastAPI `def` endpoints so FastAPI executes them in its worker pool.
- Moved shared Supabase token validation into a threadpool-backed helper.
- Moved Google avatar synchronisation out of the authentication response path and rate-limited background attempts per user.
- Removed unnecessary `extracted_text` fields from course-list queries and fetches only the plan-allowed number of question metadata rows.
- Avoided repeating the daily streak update request on every dashboard visit.
- Removed global KaTeX CSS from the root layout; the question viewer retains its route-specific import.

## Render environment
Set this variable on the SparkL FastAPI service:

`SPARKL_IDLE_TIMEOUT_SECONDS=3600`

The backend defaults to 3600 seconds when the variable is absent.

Render Free still sleeps after a period without traffic. These code changes reduce application work and improve session handling, but they do not prevent Render Free cold starts.

## Validation performed
- Python source compilation passed.
- Five idle-session policy unit tests passed.
- TypeScript/TSX syntax transpilation passed for all changed frontend files.
- A full `npm ci` did not finish in the available environment, so `npm run build` and the full TypeScript project check were not completed.
- No production deployment was made.

## Deployment
1. Review the changed files and commit them to the repository branch connected to Vercel and Render.
2. Set `SPARKL_IDLE_TIMEOUT_SECONDS=3600` in Render and deploy the backend.
3. Deploy the frontend through Vercel.
4. Test a regular login, navigation between dashboard/study/community/admin, activity reset, the one-minute warning, logout after inactivity, and reopening the site after more than one hour.
5. For a quick controlled expiry test in a test account, set `localStorage.setItem("sp_last_active", String(Date.now() - 3601000))` in the browser console and reload an authenticated page. The manager should sign out the local browser session.
