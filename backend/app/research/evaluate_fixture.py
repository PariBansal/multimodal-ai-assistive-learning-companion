import json
import sys
from pathlib import Path

from app.research.metrics import citation_precision, latency_summary, quiz_improvement, token_overlap_faithfulness, word_error_rate


def evaluate(path: Path) -> dict:
    fixture = json.loads(path.read_text(encoding="utf-8"))
    if fixture.get("fixture_type") != "synthetic_only_not_experimental_results":
        raise ValueError("Fixture must be explicitly labeled synthetic.")
    answers = fixture["answers"]
    return {
        "fixture_type": fixture["fixture_type"],
        "ocr_word_error_rates": [word_error_rate(row["reference"], row["hypothesis"]) for row in fixture["ocr"]],
        "speech_word_error_rates": [word_error_rate(row["reference"], row["hypothesis"]) for row in fixture["speech"]],
        "citation_precision": [citation_precision(row["cited_chunk_ids"], set(row["supported_chunk_ids"])) for row in answers],
        "answer_faithfulness_overlap_proxy": [token_overlap_faithfulness(row["answer"], row["sources"]) for row in answers],
        "adaptive_score_change": [quiz_improvement(row["first_attempt_scores"], row["later_attempt_scores"]) for row in fixture["adaptive_learning"]],
        "processing_latency_summary_ms": latency_summary(fixture["processing_latency_ms"]),
    }


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python -m app.research.evaluate_fixture PATH_TO_SYNTHETIC_JSON")
    print(json.dumps(evaluate(Path(sys.argv[1])), indent=2))


if __name__ == "__main__":
    main()
