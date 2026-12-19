from fastapi import Depends, HTTPException
from fastapi.concurrency import run_in_threadpool

from app.auth import get_current_user
from app.supabase_client import supabase

# Mirrors ALL_NAV in frontend/src/app/admin/layout.tsx — keep in sync.
# "super_admin" implicitly has access to everything; it never needs to be
# listed explicitly in ROUTE_ROLES below.
ROUTE_ROLES = {
    "moderation": {"moderator", "content_manager"},
    "site_data":  {"content_manager"},
    "users":      set(),  # super_admin only
}


async def _load_admin_profile(user_id: str) -> dict:
    profile_res = await run_in_threadpool(
        lambda: (
            supabase.table("profiles")
            .select("is_admin, admin_role")
            .eq("id", user_id)
            .single()
            .execute()
        )
    )
    profile = profile_res.data
    if not profile or not profile.get("is_admin"):
        raise HTTPException(status_code=403, detail="Admin access required")
    return profile


async def get_current_admin(user_id: str = Depends(get_current_user)) -> str:
    """Any admin (whatever their admin_role). Use require_admin_role for
    endpoints that a specific admin_role shouldn't reach — is_admin alone is
    not enough to authorize every admin route."""
    await _load_admin_profile(user_id)
    return user_id


def require_admin_role(scope: str):
    """Dependency factory enforcing the same role boundaries the admin nav
    shows on the frontend, but on the server, where a direct API call can't
    bypass them. `scope` is a key into ROUTE_ROLES; super_admin always passes."""
    allowed = ROUTE_ROLES[scope]

    async def _check(user_id: str = Depends(get_current_user)) -> str:
        profile = await _load_admin_profile(user_id)
        role = profile.get("admin_role")
        if role == "super_admin":
            return user_id
        if role not in allowed:
            raise HTTPException(status_code=403, detail="Not permitted for your admin role")
        return user_id

    return _check