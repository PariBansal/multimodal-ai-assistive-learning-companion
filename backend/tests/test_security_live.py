import json
import os
from urllib.parse import quote

import httpx
import pytest


REQUIRED = (
    "SUPABASE_URL",
    "SUPABASE_ANON_KEY",
    "AUDIT_STUDENT_A_TOKEN",
    "AUDIT_STUDENT_B_TOKEN",
    "AUDIT_STUDENT_B_PRIVATE_ROWS",
    "AUDIT_STUDENT_B_COURSE_ROWS",
    "AUDIT_STUDENT_A_ID",
)


@pytest.fixture(scope="module")
def audit_context():
    missing = [name for name in REQUIRED if not os.getenv(name)]
    if missing:
        pytest.skip("Staging RLS audit credentials/row fixtures are not configured: " + ", ".join(missing))
    base = os.environ["SUPABASE_URL"].rstrip("/") + "/rest/v1/"
    return {
        "base": base,
        "anon": os.environ["SUPABASE_ANON_KEY"],
        "student_a": os.environ["AUDIT_STUDENT_A_TOKEN"],
        "student_b": os.environ["AUDIT_STUDENT_B_TOKEN"],
        "private_rows": json.loads(os.environ["AUDIT_STUDENT_B_PRIVATE_ROWS"]),
        "course_rows": json.loads(os.environ["AUDIT_STUDENT_B_COURSE_ROWS"]),
        "student_a_id": os.environ["AUDIT_STUDENT_A_ID"],
    }


def _select(context, token, table, filters):
    params = {"select": "*"}
    params.update({column: f"eq.{value}" for column, value in filters.items()})
    return httpx.get(
        context["base"] + quote(table, safe=""),
        params=params,
        headers={"apikey": context["anon"], "Authorization": f"Bearer {token}"},
        timeout=15,
    )


def test_student_a_cannot_read_student_b_private_rows(audit_context):
    for table, filters in audit_context["private_rows"].items():
        visible_to_b = _select(audit_context, audit_context["student_b"], table, filters)
        visible_to_a = _select(audit_context, audit_context["student_a"], table, filters)
        assert visible_to_b.status_code == 200, f"fixture owner cannot read {table}: {visible_to_b.text}"
        assert visible_to_b.json(), f"owner fixture is missing for {table}"
        assert visible_to_a.status_code == 200, f"cross-account query failed for {table}: {visible_to_a.text}"
        assert visible_to_a.json() == [], f"student A can read student B's {table} row"


def test_student_a_cannot_read_another_course_assignments_or_materials(audit_context):
    for table, filters in audit_context["course_rows"].items():
        visible_to_b = _select(audit_context, audit_context["student_b"], table, filters)
        visible_to_a = _select(audit_context, audit_context["student_a"], table, filters)
        assert visible_to_b.status_code == 200 and visible_to_b.json(), f"course fixture is not visible to its enrolled owner for {table}"
        assert visible_to_a.status_code == 200, f"cross-course query failed for {table}: {visible_to_a.text}"
        assert visible_to_a.json() == [], f"student A can read another course's {table}"


def test_student_cannot_promote_self_to_admin(audit_context):
    headers = {"apikey": audit_context["anon"], "Authorization": f"Bearer {audit_context['student_a']}", "Content-Type": "application/json", "Prefer": "return=representation"}
    response = httpx.patch(
        audit_context["base"] + "profiles",
        params={"id": f"eq.{audit_context['student_a_id']}"},
        headers=headers,
        json={"role": "admin"},
        timeout=15,
    )
    assert response.status_code >= 400, "profile role trigger should reject self-promotion"
    profile = _select(audit_context, audit_context["student_a"], "profiles", {"id": audit_context["student_a_id"]})
    assert profile.status_code == 200 and profile.json()
    assert profile.json()[0]["role"] == "student"
