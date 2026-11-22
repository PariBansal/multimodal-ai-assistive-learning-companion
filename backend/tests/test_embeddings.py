from types import SimpleNamespace

import pytest

from app.services import embeddings


def test_configured_embedding_failure_is_not_silently_changed_to_another_mode(monkeypatch):
    monkeypatch.setattr(embeddings.settings, "openai_api_key", "configured")

    class BrokenOpenAI:
        def __init__(self, **_kwargs):
            self.embeddings = self

        def create(self, **_kwargs):
            raise OSError("provider unavailable")

    monkeypatch.setattr(embeddings, "OpenAI", BrokenOpenAI)
    with pytest.raises(RuntimeError, match="configured embedding provider is unavailable"):
        embeddings.embed_many(["source text"])


def test_configured_embedding_results_keep_provider_order(monkeypatch):
    monkeypatch.setattr(embeddings.settings, "openai_api_key", "configured")

    class FakeOpenAI:
        def __init__(self, **_kwargs):
            self.embeddings = self

        def create(self, **_kwargs):
            return SimpleNamespace(data=[SimpleNamespace(index=1, embedding=[0.2]), SimpleNamespace(index=0, embedding=[0.1])])

    monkeypatch.setattr(embeddings, "OpenAI", FakeOpenAI)
    vectors, mode = embeddings.embed_many(["first", "second"])
    assert vectors == [[0.1], [0.2]]
    assert mode == "openai-text-embedding-3-small"
