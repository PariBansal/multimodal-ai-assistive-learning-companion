import json
import sys
from pathlib import Path

from app.research.metrics import ndcg_at_k, precision_at_k, recall_at_k, reciprocal_rank


def evaluate(path: Path, k: int = 5) -> dict:
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not records:
        raise ValueError("Evaluation file contains no records.")
    scores = []
    for record in records:
        retrieved = record["retrieved_chunk_ids"]
        relevant = set(record["relevant_chunk_ids"])
        scores.append({"recall_at_k": recall_at_k(retrieved, relevant, k), "precision_at_k": precision_at_k(retrieved, relevant, k), "mrr": reciprocal_rank(retrieved, relevant), "ndcg_at_k": ndcg_at_k(retrieved, relevant, k)})
    return {"record_count": len(scores), "k": k, "means": {key: sum(row[key] for row in scores) / len(scores) for key in scores[0]}, "results": scores}


def main() -> None:
    if len(sys.argv) not in (2, 3):
        raise SystemExit("Usage: python -m app.research.benchmark PATH_TO_JSONL [K]")
    print(json.dumps(evaluate(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) == 3 else 5), indent=2))


if __name__ == "__main__":
    main()
