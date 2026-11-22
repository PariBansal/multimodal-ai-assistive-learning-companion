from functools import lru_cache
from supabase import Client, create_client

from app.config import settings


@lru_cache(maxsize=1)
def admin_client() -> Client:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise RuntimeError("Supabase backend credentials are not configured.")
    return create_client(settings.supabase_url, settings.supabase_service_role_key)


def verify_user(access_token: str) -> dict:
    if not settings.supabase_url or not settings.supabase_anon_key:
        raise RuntimeError("Supabase Auth credentials are not configured.")
    auth_client = create_client(settings.supabase_url, settings.supabase_anon_key)
    try:
        result = auth_client.auth.get_user(access_token)
    except Exception as exc:
        raise ValueError("Invalid authentication token.") from exc
    if not result.user:
        raise ValueError("Invalid authentication token.")
    return {"id": str(result.user.id), "email": result.user.email}
