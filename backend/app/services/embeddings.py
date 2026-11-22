from openai import OpenAI

from app.config import settings
from app.services.text import local_embedding


def embed_many(texts: list[str]) -> tuple[list[list[float]], str]:
    if settings.openai_api_key and texts:
        try:
            result = OpenAI(api_key=settings.openai_api_key).embeddings.create(model="text-embedding-3-small", input=texts)
            ordered = sorted(result.data, key=lambda row: row.index)
            return [row.embedding for row in ordered], "openai-text-embedding-3-small"
        except Exception as exc:
            raise RuntimeError("The configured embedding provider is unavailable; processing was not completed.") from exc
    return [local_embedding(text) for text in texts], "hashed-lexical-offline"
