import json
from openai import OpenAI

from app.config import settings
from app.services.store import admin_client


def generate_and_save(user_id: str, source_text: str, kind: str, topic: str) -> dict:
    sentences = [part.strip() for part in source_text.replace("\n", " ").split(". ") if len(part.strip()) > 35]
    if not sentences:
        raise ValueError("The supplied text is too short to generate study material.")
    content: dict
    mode = "extractive-development"
    if settings.openai_api_key:
        try:
            response = OpenAI(api_key=settings.openai_api_key).chat.completions.create(model=settings.openai_model, response_format={"type": "json_object"}, messages=[{"role": "system", "content": "Generate educational study materials only from source text. Return JSON matching the requested kind. Do not add unsupported facts."}, {"role": "user", "content": f"Kind: {kind}; topic: {topic}\nSource:\n{source_text[:20000]}"}])
            content = json.loads(response.choices[0].message.content or "{}")
            mode = "openai"
        except Exception:
            content = _extractive_content(sentences, kind)
    else:
        content = _extractive_content(sentences, kind)
    kind_for_storage = kind if kind in {"flashcards", "quiz"} else "note"
    record = admin_client().table("learning_items").insert({"user_id": user_id, "kind": kind_for_storage, "title": f"{kind.title()}: {topic or 'Study material'}", "detail": json.dumps(content), "metadata": {"generated": True, "mode": mode, "topic": topic}}).execute().data[0]
    return {"mode": mode, "kind": kind, "content": content, "saved_item_id": record["id"]}


def _extractive_content(sentences: list[str], kind: str) -> dict:
    if kind == "summary":
        return {"summary": " ".join(sentences[:5])}
    if kind == "concepts":
        return {"concepts": sentences[:8]}
    if kind == "flashcards":
        return {"cards": [{"front": f"Explain: {sentence[:90]}", "back": sentence} for sentence in sentences[:8]], "mode": "extractive practice prompts; no generative model configured"}
    if kind == "quiz":
        return {"questions": [{"type": "short_answer", "question": f"In your own words, explain: {sentence[:120]}", "answer_key": sentence} for sentence in sentences[:6]], "mode": "source-derived practice prompts; review before assigning"}
    return {"notes": sentences[:10]}
