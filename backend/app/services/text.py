import re
from collections import Counter
from math import log, sqrt

STOP_WORDS = {"a", "about", "an", "and", "are", "as", "at", "be", "but", "by", "can", "could", "did", "do", "does", "for", "from", "give", "help", "how", "i", "in", "is", "it", "of", "on", "or", "please", "should", "tell", "that", "the", "this", "to", "was", "what", "when", "where", "which", "who", "why", "with", "would", "you"}


def normalize_text(text: str) -> str:
    text = text.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[\t ]+", " ", line).strip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def chunk_text(text: str, size: int = 1100, overlap: int = 160) -> list[str]:
    text = normalize_text(text)
    if not text:
        return []
    chunks: list[str] = []
    cursor = 0
    while cursor < len(text):
        end = min(len(text), cursor + size)
        if end < len(text):
            boundary = max(text.rfind("\n", cursor + size // 2, end), text.rfind(". ", cursor + size // 2, end))
            if boundary > cursor:
                end = boundary + (1 if text[boundary] == "\n" else 2)
        chunk = text[cursor:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        cursor = max(cursor + 1, end - overlap)
    return chunks


def local_embedding(text: str, dimensions: int = 384) -> list[float]:
    """Deterministic hashed token vectors for offline retrieval; not a semantic model."""
    vector = [0.0] * dimensions
    for token, count in Counter(re.findall(r"[a-z0-9]+", text.lower())).items():
        index = sum((i + 1) * ord(char) for i, char in enumerate(token)) % dimensions
        vector[index] += 1 + min(count, 4) * 0.1
    norm = sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector] if norm else vector


def cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        return 0.0
    return sum(a * b for a, b in zip(left, right))


def clean_retrieval_passage(text: str) -> str:
    lines = [
        line for line in text.splitlines()
        if "table of contents" not in line.lower()
        and not re.search(r"\.{3,}", line)
    ]
    cleaned = normalize_text("\n".join(lines))
    return cleaned if len(re.findall(r"[a-z]{2,}", cleaned.lower())) >= 20 else ""


def lexical_relevance(query: str, passage: str, corpus: list[str] | None = None) -> float:
    query_terms = {term for term in re.findall(r"[a-z0-9]+", query.lower()) if len(term) > 2 and term not in STOP_WORDS}
    if not query_terms:
        return 0.0
    passage_terms = set(re.findall(r"[a-z0-9]+", passage.lower()))
    if not corpus:
        return len(query_terms & passage_terms) / len(query_terms)
    tokenized_corpus = [set(re.findall(r"[a-z0-9]+", item.lower())) for item in corpus]
    weights = {term: log((len(tokenized_corpus) + 1) / (sum(term in tokens for tokens in tokenized_corpus) + 1)) + 1 for term in query_terms}
    total_weight = sum(weights.values())
    return sum(weights[term] for term in query_terms if term in passage_terms) / total_weight


def citation_excerpt(passage: str, query: str, limit: int = 450) -> str:
    if len(passage) <= limit:
        return passage
    terms = {term for term in re.findall(r"[a-z0-9]+", query.lower()) if len(term) > 2 and term not in STOP_WORDS}
    positions = [match.start() for match in re.finditer(r"[a-z0-9]+", passage.lower()) if match.group() in terms]
    if not positions:
        return passage[:limit].rsplit(" ", 1)[0]
    candidates = []
    for position in positions:
        start = max(0, min(position - limit // 3, len(passage) - limit))
        while start > 0 and not passage[start - 1].isspace():
            start += 1
        excerpt = passage[start:start + limit].strip()
        candidates.append((lexical_relevance(query, excerpt), excerpt))
    return max(candidates, key=lambda candidate: candidate[0])[1].rsplit(" ", 1)[0]
