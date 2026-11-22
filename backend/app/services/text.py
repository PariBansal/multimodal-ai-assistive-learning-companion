import re
from collections import Counter
from math import sqrt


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
