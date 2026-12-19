"""Shared validation for the browser-reported SparkL inactivity timestamp."""
from __future__ import annotations


def idle_session_error(
    activity_header: str | None,
    *,
    now_ms: int,
    timeout_seconds: int = 3600,
) -> str | None:
    """Return an error reason when a supplied activity timestamp is invalid/stale.

    A missing header is allowed for existing external API clients. The SparkL
    browser client always sends this header after its global session manager is
    mounted. Timestamp freshness is a UX/session-expiry safeguard, not a
    substitute for Supabase access-token verification.
    """
    if activity_header is None:
        return None

    try:
        last_activity_ms = int(activity_header)
    except (TypeError, ValueError):
        return "invalid_activity_timestamp"

    age_ms = now_ms - last_activity_ms
    if age_ms < -60_000:
        return "invalid_activity_timestamp"
    if age_ms >= timeout_seconds * 1000:
        return "inactivity_timeout"
    return None
