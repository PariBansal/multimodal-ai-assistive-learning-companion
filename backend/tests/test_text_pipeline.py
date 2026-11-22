from app.services.text import chunk_text, cosine, lexical_relevance, local_embedding, normalize_text
from app.research.metrics import ndcg_at_k, precision_at_k, recall_at_k, reciprocal_rank, token_overlap_faithfulness, word_error_rate, quiz_improvement


def test_normalize_text_removes_nul_and_excess_whitespace():
    assert normalize_text("a\r\n\r\n\r\nb\x00") == "a\n\nb"


def test_chunks_preserve_content_and_boundaries():
    text = "Sentence one. " * 180
    parts = chunk_text(text, size=150, overlap=20)
    assert len(parts) > 1
    assert all(parts)
    assert "Sentence one." in " ".join(parts)


def test_local_vectors_are_repeatable_and_cosine_orders_matching_terms():
    first = local_embedding("cell membrane biology")
    assert first == local_embedding("cell membrane biology")
    assert cosine(first, local_embedding("cell membrane")) > cosine(first, local_embedding("roman empire"))


def test_offline_retrieval_ignores_question_stop_words_and_requires_topic_overlap():
    passage = "Photosynthesis converts light into chemical energy in plants."
    assert lexical_relevance("What is photosynthesis?", passage) == 1
    assert lexical_relevance("How is it done?", passage) == 0


def test_retrieval_metrics():
    results = ["a", "x", "b"]
    relevant = {"a", "b"}
    assert recall_at_k(results, relevant, 3) == 1
    assert precision_at_k(results, relevant, 2) == 0.5
    assert reciprocal_rank(results, relevant) == 1
    assert 0 < ndcg_at_k(results, relevant, 3) <= 1


def test_transcription_and_grounding_metrics():
    assert word_error_rate("a small sample", "a sample") == 1 / 3
    assert token_overlap_faithfulness("cell structure", "cell structure supports life") == 1
    assert quiz_improvement([40, 50], [70, 80]) == 30


def test_latency_summary_is_descriptive_not_a_claim():
    from app.research.metrics import latency_summary
    assert latency_summary([10, 20, 30])["mean_ms"] == 20
    assert latency_summary([]) is None
