import os

import pytest


@pytest.mark.skipif(not os.getenv("SUPABASE_URL") or not os.getenv("SUPABASE_ANON_KEY"), reason="Live Supabase credentials are not configured")
def test_anonymous_data_api_cannot_read_private_documents():
    from postgrest.exceptions import APIError
    from supabase import create_client

    client = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_ANON_KEY"])
    try:
        response = client.table("documents").select("id").limit(1).execute()
    except APIError:
        return
    assert response.data == []
