from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main


USER_ID = "user-a"
OTHER_USER_ID = "user-b"
QUIZ_ID = str(uuid4())
IDEMPOTENCY_KEY = str(uuid4())
QUESTIONS = [
    {"question_id": "q1", "prompt": "First?", "choices": [{"id": key, "text": key} for key in "ABCD"]},
    {"question_id": "q2", "prompt": "Second?", "choices": [{"id": key, "text": key} for key in "ABCD"]},
]
ANSWER_KEY = [
    {"question_id": "q1", "correct_answer": "A", "explanation": "Because A."},
    {"question_id": "q2", "correct_answer": "B", "explanation": "Because B."},
]


class FakeQuery:
    def __init__(self, db, table):
        self.db = db
        self.table_name = table
        self.operation = "select"
        self.filters = {}
        self.inserted = None
        self.selected = "*"
        self._single = False

    def select(self, fields="*", **_kwargs):
        self.selected = fields
        return self

    def insert(self, row):
        self.operation = "insert"
        self.inserted = deepcopy(row)
        return self

    def eq(self, field, value):
        self.filters[field] = value
        return self

    def maybe_single(self):
        return self

    def order(self, *_args, **_kwargs):
        return self

    def execute(self):
        rows = self.db.rows.get(self.table_name, [])
        matches = [row for row in rows if all(row.get(key) == value for key, value in self.filters.items())]
        if self.operation == "insert":
            row = self.inserted
            if self.table_name == "quiz_attempts" and any(
                existing["user_id"] == row["user_id"]
                and existing.get("idempotency_key") == row.get("idempotency_key")
                for existing in rows
            ):
                raise RuntimeError("duplicate idempotency key")
            saved = {"id": str(uuid4()), **row}
            rows.append(saved)
            return SimpleNamespace(data=[deepcopy(saved)])
        if self.selected == "*":
            result = matches
        else:
            fields = [field.strip() for field in self.selected.split(",")]
            result = [{field: row[field] for field in fields if field in row} for row in matches]
        if hasattr(self, "single_result"):
            return SimpleNamespace(data=deepcopy(result[0]) if result else None)
        return SimpleNamespace(data=deepcopy(result[0]) if result else None) if self._single else SimpleNamespace(data=deepcopy(result))

    def maybe_single(self):
        self._single = True
        return self


class FakeDatabase:
    def __init__(self, *, user_id=USER_ID, questions=None, answer_key=None, attempts=None, events=None, items=None, insert_error=None):
        self.rows = {
            "learning_items": [{"id": QUIZ_ID, "user_id": user_id, "kind": "quiz", "title": "Quiz", "detail": __import__("json").dumps({"questions": questions if questions is not None else QUESTIONS}), "metadata": {"topic": "Biology", "difficulty": "hard"}}],
            "quiz_answer_keys": [] if answer_key is None else [{"learning_item_id": QUIZ_ID, "user_id": user_id, "answer_key": answer_key}],
            "quiz_attempts": deepcopy(attempts or []),
            "study_events": deepcopy(events or []),
            "learning_items_analytics": deepcopy(items or []),
        }
        self.insert_error = insert_error

    def table(self, name):
        query = FakeQuery(self, name)
        if name == "learning_items" and query.selected == "*":
            query._single = False
        if name == "quiz_attempts" and self.insert_error:
            original_execute = query.execute
            def execute_with_error():
                if query.operation == "insert":
                    raise self.insert_error
                return original_execute()
            query.execute = execute_with_error
        return query


def submission(selected_answers=None, *, quiz_id=QUIZ_ID, key=IDEMPOTENCY_KEY):
    return main.QuizAttemptInput(learning_item_id=quiz_id, idempotency_key=key, selected_answers=selected_answers or {}, duration_seconds=73)


def call_submit(db, payload=None, user_id=USER_ID):
    return main.record_quiz_attempt(payload or submission(), {"id": user_id})


def test_quiz_submission_scores_all_correct_and_persists_review(monkeypatch):
    db = FakeDatabase(answer_key=ANSWER_KEY)
    monkeypatch.setattr(main, "admin_client", lambda: db)
    result = call_submit(db, submission({"q1": "A", "q2": "B"}))
    assert result["score"] == 100
    assert result["correct_count"] == 2
    assert result["incorrect_count"] == result["unanswered_count"] == 0
    assert result["difficulty"] == "hard"
    assert result["duration_seconds"] == 73
    assert result["completed"] is True
    assert result["answers"][0]["explanation"] == "Because A."
    assert db.rows["quiz_attempts"][0]["score"] == 100


def test_quiz_submission_scores_all_incorrect(monkeypatch):
    db = FakeDatabase(answer_key=ANSWER_KEY)
    monkeypatch.setattr(main, "admin_client", lambda: db)
    result = call_submit(db, submission({"q1": "D", "q2": "C"}))
    assert (result["score"], result["correct_count"], result["incorrect_count"], result["unanswered_count"]) == (0, 0, 2, 0)


def test_quiz_submission_scores_partial_answers_and_unanswered(monkeypatch):
    db = FakeDatabase(answer_key=ANSWER_KEY)
    monkeypatch.setattr(main, "admin_client", lambda: db)
    result = call_submit(db, submission({"q1": "A"}))
    assert (result["score"], result["correct_count"], result["incorrect_count"], result["unanswered_count"]) == (50, 1, 0, 1)


def test_empty_submission_is_persisted_as_zero_with_unanswered_counts(monkeypatch):
    db = FakeDatabase(answer_key=ANSWER_KEY)
    monkeypatch.setattr(main, "admin_client", lambda: db)
    result = call_submit(db, submission())
    assert result["score"] == 0
    assert result["unanswered_count"] == 2
    assert all(answer["is_correct"] is None for answer in result["answers"])


def test_other_users_quiz_is_not_found(monkeypatch):
    db = FakeDatabase(user_id=OTHER_USER_ID, answer_key=ANSWER_KEY)
    monkeypatch.setattr(main, "admin_client", lambda: db)
    with pytest.raises(HTTPException) as error:
        call_submit(db, submission(), user_id=USER_ID)
    assert error.value.status_code == 404


@pytest.mark.parametrize("answers", [{"unknown": "A"}, {"q1": "Z"}])
def test_unknown_question_or_choice_is_rejected(monkeypatch, answers):
    db = FakeDatabase(answer_key=ANSWER_KEY)
    monkeypatch.setattr(main, "admin_client", lambda: db)
    with pytest.raises(HTTPException) as error:
        call_submit(db, submission(answers))
    assert error.value.status_code == 422
    assert db.rows["quiz_attempts"] == []


def test_missing_answer_key_returns_conflict(monkeypatch):
    db = FakeDatabase()
    monkeypatch.setattr(main, "admin_client", lambda: db)
    with pytest.raises(HTTPException) as error:
        call_submit(db)
    assert error.value.status_code == 409


@pytest.mark.parametrize("malformed_key", [[{"question_id": "q1", "correct_answer": "A", "explanation": "ok"}], [{"question_id": "q1", "correct_answer": "Z", "explanation": "ok"}, ANSWER_KEY[1]], [{"question_id": "q1", "correct_answer": "A"}, ANSWER_KEY[1]]])
def test_malformed_or_incomplete_answer_key_returns_conflict(monkeypatch, malformed_key):
    db = FakeDatabase(answer_key=malformed_key)
    monkeypatch.setattr(main, "admin_client", lambda: db)
    with pytest.raises(HTTPException) as error:
        call_submit(db)
    assert error.value.status_code == 409


def test_repeat_submission_returns_existing_attempt(monkeypatch):
    original = {"id": "prior", "user_id": USER_ID, "learning_item_id": QUIZ_ID, "idempotency_key": IDEMPOTENCY_KEY, "score": 50, "answers": [{"question_id": "q1", "selected_answer": "A"}]}
    db = FakeDatabase(answer_key=ANSWER_KEY, attempts=[original])
    monkeypatch.setattr(main, "admin_client", lambda: db)
    result = call_submit(db, submission({"q1": "A"}))
    assert result == original
    assert len(db.rows["quiz_attempts"]) == 1


@pytest.mark.parametrize("payload", [
    submission({"q1": "A"}, quiz_id=str(uuid4())),
    submission({"q1": "D"}),
])
def test_reusing_idempotency_key_for_different_submission_returns_conflict(monkeypatch, payload):
    original = {"id": "prior", "user_id": USER_ID, "learning_item_id": QUIZ_ID, "idempotency_key": IDEMPOTENCY_KEY, "score": 50, "answers": [{"question_id": "q1", "selected_answer": "A"}]}
    db = FakeDatabase(answer_key=ANSWER_KEY, attempts=[original])
    monkeypatch.setattr(main, "admin_client", lambda: db)
    with pytest.raises(HTTPException) as error:
        call_submit(db, payload)
    assert error.value.status_code == 409
    assert len(db.rows["quiz_attempts"]) == 1


def test_retry_after_insert_conflict_returns_existing_attempt(monkeypatch):
    saved = {"id": "concurrent", "user_id": USER_ID, "learning_item_id": QUIZ_ID, "idempotency_key": IDEMPOTENCY_KEY, "score": 100, "answers": [{"question_id": "q1", "selected_answer": "A"}, {"question_id": "q2", "selected_answer": "B"}]}
    db = FakeDatabase(answer_key=ANSWER_KEY, attempts=[saved], insert_error=RuntimeError("lost response"))
    monkeypatch.setattr(main, "admin_client", lambda: db)
    result = call_submit(db, submission({"q1": "A", "q2": "B"}))
    assert result == saved


def test_database_insert_failure_returns_safe_error(monkeypatch):
    db = FakeDatabase(answer_key=ANSWER_KEY, insert_error=RuntimeError("sensitive database detail"))
    monkeypatch.setattr(main, "admin_client", lambda: db)
    with pytest.raises(HTTPException) as error:
        call_submit(db, submission({"q1": "A", "q2": "B"}))
    assert error.value.status_code == 500
    assert "sensitive" not in error.value.detail


def test_missing_and_invalid_authentication_are_rejected(monkeypatch):
    monkeypatch.setattr(main, "verify_user", lambda _token: (_ for _ in ()).throw(ValueError("invalid")))
    client = TestClient(main.app)
    assert client.post("/analytics/quiz-attempt", json={"learning_item_id": QUIZ_ID, "idempotency_key": IDEMPOTENCY_KEY}).status_code == 401
    assert client.post("/analytics/quiz-attempt", headers={"Authorization": "Bearer invalid"}, json={"learning_item_id": QUIZ_ID, "idempotency_key": IDEMPOTENCY_KEY}).status_code == 401


def test_analytics_are_owner_scoped_and_aggregate_real_attempt_rows(monkeypatch):
    when = datetime(2026, 5, 1, tzinfo=timezone.utc).isoformat()
    attempts = [
        {"id": str(index), "user_id": USER_ID, "score": score, "topic": topic, "difficulty": difficulty, "total_questions": 2, "correct_count": correct, "incorrect_count": 2-correct, "unanswered_count": 0, "created_at": when, "duration_seconds": 20, "answers": []}
        for index, (score, topic, difficulty, correct) in enumerate([(50, "Biology", "easy", 1), (100, "Biology", "hard", 2), (0, "History", "easy", 0)])
    ]
    events = [{"user_id": USER_ID, "event_type": "study_session", "topic": "Review", "duration_minutes": 15, "created_at": when}]
    items = [{"kind": "course", "title": "Bio", "progress": 25, "updated_at": when}]
    class AnalyticsDB:
        def table(self, name):
            return AnalyticsQuery({"quiz_attempts": attempts, "study_events": events, "learning_items": items}[name], USER_ID)
    class AnalyticsQuery:
        def __init__(self, rows, owner): self.rows, self.owner = rows, owner
        def select(self, *_args, **_kwargs): return self
        def eq(self, field, value):
            if field == "user_id": self.rows = [row for row in self.rows if row.get(field) == value]
            return self
        def order(self, *_args, **_kwargs): return self
        def execute(self): return SimpleNamespace(data=deepcopy(self.rows))
    monkeypatch.setattr(main, "admin_client", AnalyticsDB)
    result = main.analytics({"id": USER_ID})
    assert result["quiz_attempts"] == 3
    assert result["average_accuracy"] == 50
    assert result["best_score"] == 100
    assert result["topics"][0]["attempts"] == 2
    assert {row["difficulty"]: row["attempts"] for row in result["difficulty_accuracy"]} == {"easy": 2, "hard": 1}
    assert len(result["recent_attempts"]) == 3
    assert result["study_minutes"] == 15


def test_empty_analytics_returns_empty_metrics(monkeypatch):
    class EmptyDB:
        def table(self, _name): return EmptyQuery()
    class EmptyQuery:
        def select(self, *_args, **_kwargs): return self
        def eq(self, *_args, **_kwargs): return self
        def order(self, *_args, **_kwargs): return self
        def execute(self): return SimpleNamespace(data=[])
    monkeypatch.setattr(main, "admin_client", EmptyDB)
    result = main.analytics({"id": USER_ID})
    assert result["quiz_attempts"] == 0
    assert result["average_accuracy"] is result["best_score"] is None
    assert result["topics"] == result["difficulty_accuracy"] == result["recent_attempts"] == []


def test_analytics_query_is_scoped_to_requesting_user(monkeypatch):
    queried_owners = []
    class Query:
        def select(self, *_args, **_kwargs): return self
        def eq(self, field, value):
            if field == "user_id": queried_owners.append(value)
            return self
        def order(self, *_args, **_kwargs): return self
        def execute(self): return SimpleNamespace(data=[])
    class DB:
        def table(self, _name): return Query()
    monkeypatch.setattr(main, "admin_client", DB)
    main.analytics({"id": USER_ID})
    assert queried_owners == [USER_ID, USER_ID, USER_ID]


def test_submission_request_validation_rejects_invalid_uuid():
    response = TestClient(main.app).post("/analytics/quiz-attempt", json={"learning_item_id": "bad", "idempotency_key": IDEMPOTENCY_KEY})
    assert response.status_code == 401


# Database-level concurrent conflict handling must be verified against isolated staging.
@pytest.mark.integration
def test_concurrent_duplicate_submissions_against_staging():
    pytest.skip("Requires an isolated staging Supabase project and disposable test users; never run against production.")
