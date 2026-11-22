from datetime import datetime, timezone
from types import SimpleNamespace

from app.services import jobs


class Query:
    def __init__(self, calls, table):
        self.calls = calls
        self.table_name = table

    def update(self, values):
        self.calls.append((self.table_name, values))
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def execute(self):
        return SimpleNamespace(data=[])


class Database:
    def __init__(self):
        self.calls = []

    def table(self, name):
        return Query(self.calls, name)


def test_dedupe_key_is_stable_and_content_sensitive():
    assert jobs.dedupe_text("user", "document") == jobs.dedupe_text("user", "document")
    assert jobs.dedupe_text("user", "document") != jobs.dedupe_text("other-user", "document")


def test_retryable_job_returns_to_queue_with_backoff(monkeypatch):
    database = Database()
    monkeypatch.setattr(jobs, "admin_client", lambda: database)
    jobs.fail({"id": "job-1", "user_id": "user-1", "job_type": "speech", "payload": {}, "attempts": 1, "max_attempts": 4}, RuntimeError("provider unavailable"))
    table, values = database.calls[0]
    assert table == "processing_jobs"
    assert values["status"] == "queued"
    assert values["error_message"] == "RuntimeError: provider unavailable"
    available_at = datetime.fromisoformat(values["available_at"])
    assert 10 <= (available_at - datetime.now(timezone.utc)).total_seconds() <= 20


def test_exhausted_document_job_marks_document_failed(monkeypatch):
    database = Database()
    monkeypatch.setattr(jobs, "admin_client", lambda: database)
    jobs.fail({"id": "job-2", "user_id": "user-1", "job_type": "document_process", "payload": {"document_id": "doc-1"}, "attempts": 4, "max_attempts": 4}, ValueError("bad file"))
    assert database.calls[0][1]["status"] == "failed"
    assert database.calls[1][0] == "documents"
    assert database.calls[1][1]["status"] == "failed"
    assert database.calls[1][1]["error_message"] == "bad file"


def test_job_failure_message_is_bounded(monkeypatch):
    database = Database()
    monkeypatch.setattr(jobs, "admin_client", lambda: database)
    jobs.fail({"id": "job-3", "user_id": "user-1", "job_type": "speech", "payload": {}, "attempts": 4, "max_attempts": 4}, RuntimeError("x" * 1200))
    assert len(database.calls[0][1]["error_message"]) <= 800
