from math import log2
import re


def recall_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
    return len(set(retrieved[:k]) & relevant) / len(relevant) if relevant else 0.0


def precision_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
    return len(set(retrieved[:k]) & relevant) / k if k > 0 else 0.0


def reciprocal_rank(retrieved: list[str], relevant: set[str]) -> float:
    return next((1 / rank for rank, item in enumerate(retrieved, 1) if item in relevant), 0.0)


def ndcg_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
    dcg = sum((1 / log2(rank + 1)) for rank, item in enumerate(retrieved[:k], 1) if item in relevant)
    ideal = sum(1 / log2(rank + 1) for rank in range(1, min(len(relevant), k) + 1))
    return dcg / ideal if ideal else 0.0


def citation_precision(cited_chunk_ids: list[str], supported_chunk_ids: set[str]) -> float:
    return len(set(cited_chunk_ids) & supported_chunk_ids) / len(set(cited_chunk_ids)) if cited_chunk_ids else 0.0


def word_error_rate(reference: str, hypothesis: str) -> float:
    ref = reference.lower().split()
    hyp = hypothesis.lower().split()
    if not ref:
        return 0.0 if not hyp else 1.0
    previous = list(range(len(hyp) + 1))
    for row, word in enumerate(ref, 1):
        current = [row]
        for column, candidate in enumerate(hyp, 1):
            current.append(min(current[-1] + 1, previous[column] + 1, previous[column - 1] + (word != candidate)))
        previous = current
    return previous[-1] / len(ref)


def token_overlap_faithfulness(answer: str, sources: str) -> float:
    answer_tokens = set(re.findall(r"[a-z0-9]+", answer.lower()))
    if not answer_tokens:
        return 1.0
    source_tokens = set(re.findall(r"[a-z0-9]+", sources.lower()))
    return len(answer_tokens & source_tokens) / len(answer_tokens)


def quiz_improvement(first_scores: list[float], later_scores: list[float]) -> float | None:
    if not first_scores or not later_scores:
        return None
    return sum(later_scores) / len(later_scores) - sum(first_scores) / len(first_scores)


def latency_summary(milliseconds: list[float]) -> dict | None:
    if not milliseconds:
        return None
    ordered = sorted(milliseconds)
    percentile_95 = ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))]
    return {"count": len(ordered), "mean_ms": sum(ordered) / len(ordered), "p50_ms": ordered[int(0.5 * (len(ordered) - 1))], "p95_ms": percentile_95, "max_ms": ordered[-1]}
