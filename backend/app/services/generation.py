import json
from openai import OpenAI

from app.config import settings
from app.services.store import admin_client


def generate_and_save(user_id: str, source_text: str, kind: str, topic: str, difficulty: str = "medium", question_count: int = 10, document_ids: list[str] | None = None) -> dict:
    sentences = [part.strip() for part in source_text.replace("\n", " ").split(". ") if len(part.strip()) > 35]
    if not sentences:
        raise ValueError("The supplied text is too short to generate study material.")
    if kind == "quiz" and not settings.openai_api_key:
        raise RuntimeError("Interactive multiple-choice quizzes require the configured AI generation service. Other study materials can still be generated offline.")

    mode = "extractive-development"
    if settings.openai_api_key:
        try:
            response = OpenAI(api_key=settings.openai_api_key).chat.completions.create(
                model=settings.openai_model,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": "Generate educational study materials only from the supplied source text. Never add unsupported facts. For kind=quiz, return exactly the requested number of multiple-choice questions as JSON: {questions:[{question_id,prompt,choices:[{id,text}],correct_answer,explanation}]}. Each question must have four choices with IDs A, B, C, D; correct_answer must be one of those IDs; explanation must be grounded in the source. Do not produce short-answer questions."},
                    {"role": "user", "content": f"Kind: {kind}; topic: {topic or 'General'}; difficulty: {difficulty}; question_count: {question_count}\nSource:\n{source_text[:20000]}"},
                ],
            )
            content = json.loads(response.choices[0].message.content or "{}")
            mode = "openai"
        except Exception as exc:
            if kind == "quiz":
                raise ValueError("A verified multiple-choice quiz could not be generated from this source. Please try a clearer or longer source.") from exc
            content = _extractive_content(sentences, kind)
    else:
        content = _extractive_content(sentences, kind)

    keys = None
    if kind == "quiz":
        content, keys = _validate_quiz(content, question_count)
    kind_for_storage = kind if kind in {"flashcards", "quiz"} else "note"
    record = admin_client().table("learning_items").insert({"user_id": user_id, "kind": kind_for_storage, "title": f"{kind.title()}: {topic or 'Study material'}", "detail": json.dumps(content), "metadata": {"generated": True, "mode": mode, "topic": topic or "General", "difficulty": difficulty if kind == "quiz" else None, "question_count": question_count if kind == "quiz" else None, "source_document_ids": document_ids or []}}).execute().data[0]
    if keys is not None:
        try:
            admin_client().table("quiz_answer_keys").insert({"learning_item_id": record["id"], "user_id": user_id, "answer_key": keys}).execute()
        except Exception:
            admin_client().table("learning_items").delete().eq("id", record["id"]).eq("user_id", user_id).execute()
            raise
    return {"mode": mode, "kind": kind, "content": content, "saved_item_id": record["id"]}


def _validate_quiz(content: dict, question_count: int) -> tuple[dict, list[dict]]:
    questions = content.get("questions")
    if not isinstance(questions, list) or len(questions) != question_count:
        raise ValueError("The generated quiz did not contain the requested number of valid questions.")
    visible = []
    keys = []
    seen = set()
    for index, row in enumerate(questions):
        if not isinstance(row, dict):
            raise ValueError("A generated quiz question was malformed.")
        question_id = str(row.get("question_id") or f"q{index + 1}")
        prompt = row.get("prompt")
        choices = row.get("choices")
        correct = row.get("correct_answer")
        explanation = row.get("explanation")
        if question_id in seen or not isinstance(prompt, str) or not prompt.strip() or not isinstance(choices, list) or len(choices) != 4:
            raise ValueError("A generated quiz question was missing a prompt or four choices.")
        choice_map = {}
        for choice in choices:
            if not isinstance(choice, dict) or not isinstance(choice.get("id"), str) or not isinstance(choice.get("text"), str) or not choice["text"].strip():
                raise ValueError("A generated quiz contained an invalid answer choice.")
            choice_map[choice["id"]] = choice["text"].strip()
        if set(choice_map) != {"A", "B", "C", "D"} or correct not in choice_map or not isinstance(explanation, str) or not explanation.strip():
            raise ValueError("A generated quiz did not include a verifiable answer and source-based explanation.")
        seen.add(question_id)
        visible.append({"question_id": question_id, "prompt": prompt.strip(), "choices": [{"id": key, "text": choice_map[key]} for key in ("A", "B", "C", "D")]})
        keys.append({"question_id": question_id, "correct_answer": correct, "explanation": explanation.strip()})
    return {"questions": visible}, keys


def _extractive_content(sentences: list[str], kind: str) -> dict:
    if kind == "summary":
        return {"summary": " ".join(sentences[:5])}
    if kind == "concepts":
        return {"concepts": sentences[:8]}
    if kind == "flashcards":
        return {"cards": [{"front": f"Explain: {sentence[:90]}", "back": sentence} for sentence in sentences[:8]], "mode": "extractive practice prompts; no generative model configured"}
    if kind == "quiz":
        raise RuntimeError("Interactive multiple-choice quizzes require the configured AI generation service.")
    return {"notes": sentences[:10]}
