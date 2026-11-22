from datetime import datetime, timezone
import logging
from time import perf_counter
import base64
import json
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from openai import OpenAI
from pydantic import BaseModel, Field

from app.config import settings
from app.services.parsers import extract_text
from app.services.embeddings import embed_many
from app.services.store import admin_client, verify_user
from app.services.text import chunk_text, cosine

app = FastAPI(title="LumenLearn AI Services", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=settings.origins, allow_credentials=True, allow_methods=["GET", "POST", "DELETE"], allow_headers=["Authorization", "Content-Type"])
logger = logging.getLogger("lumenlearn.api")


@app.middleware("http")
async def request_metrics(request, call_next):
    started = perf_counter()
    response = await call_next(request)
    logger.info(json.dumps({"event": "http_request", "method": request.method, "path": request.url.path, "status": response.status_code, "duration_ms": round((perf_counter() - started) * 1000, 2)}))
    return response


def current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Bearer authentication required.")
    try:
        return verify_user(authorization.split(" ", 1)[1])
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


class CourseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    published: bool = False


class TopicCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    position: int = Field(default=0, ge=0)


class RoleUpdate(BaseModel):
    role: str = Field(pattern="^(student|teacher|admin)$")


class ProcessRequest(BaseModel):
    document_id: str


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    question: str = Field(min_length=2, max_length=4000)
    document_ids: list[str] = Field(default_factory=list, max_length=30)


class ImageQuestion(BaseModel):
    document_id: str
    question: str = Field(default="Describe this educational image and explain any visible diagram.", min_length=2, max_length=2000)


class QuizAttemptInput(BaseModel):
    topic: str = Field(default="General", max_length=200)
    score: float = Field(ge=0, le=100)
    total_questions: int = Field(gt=0, le=500)
    answers: list = Field(default_factory=list, max_length=500)


class StudyEventInput(BaseModel):
    event_type: str = Field(pattern="^(study_session|topic_completed|feedback)$")
    topic: str = Field(default="", max_length=200)
    duration_minutes: int = Field(default=0, ge=0, le=1440)
    outcome: dict = Field(default_factory=dict)


class GenerateRequest(BaseModel):
    source_text: str = Field(min_length=30, max_length=30000)
    kind: str = Field(pattern="^(summary|flashcards|quiz|notes|concepts)$")
    topic: str = Field(default="", max_length=300)


def require_role(user_id: str, allowed: set[str]) -> str:
    profile = admin_client().table("profiles").select("role").eq("id", user_id).maybe_single().execute().data
    role = profile["role"] if profile else "student"
    if role not in allowed:
        raise HTTPException(status_code=403, detail="This action requires an elevated account role.")
    return role


@app.get("/courses")
def list_courses(user: dict = Depends(current_user)):
    db = admin_client()
    role = require_role(user["id"], {"student", "teacher", "admin"})
    query = db.table("courses").select("*")
    if role == "student":
        query = query.eq("published", True)
    elif role == "teacher":
        query = query.eq("teacher_id", user["id"])
    return query.order("updated_at", desc=True).execute().data


@app.post("/courses")
def create_course(payload: CourseCreate, user: dict = Depends(current_user)):
    require_role(user["id"], {"teacher", "admin"})
    result = admin_client().table("courses").insert({"teacher_id": user["id"], **payload.model_dump()}).execute()
    return result.data[0]


@app.post("/courses/{course_id}/topics")
def add_course_topic(course_id: str, payload: TopicCreate, user: dict = Depends(current_user)):
    require_role(user["id"], {"teacher", "admin"})
    db = admin_client()
    course = db.table("courses").select("id").eq("id", course_id).eq("teacher_id", user["id"]).maybe_single().execute().data
    if not course:
        raise HTTPException(status_code=404, detail="Course not found or not owned by this teacher.")
    return db.table("course_topics").insert({"course_id": course_id, **payload.model_dump()}).execute().data[0]


@app.get("/admin/users")
def admin_users(user: dict = Depends(current_user)):
    require_role(user["id"], {"admin"})
    db = admin_client()
    profiles = db.table("profiles").select("id,first_name,last_name,role,updated_at").execute().data or []
    return profiles


@app.patch("/admin/users/{user_id}/role")
def update_user_role(user_id: str, payload: RoleUpdate, user: dict = Depends(current_user)):
    require_role(user["id"], {"admin"})
    if user_id == user["id"] and payload.role != "admin":
        raise HTTPException(status_code=409, detail="Administrators cannot remove their own final admin role through this endpoint.")
    result = admin_client().table("profiles").update({"role": payload.role, "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", user_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="User profile not found.")
    return {"id": user_id, "role": payload.role}


@app.get("/health")
def health():
    return {"status": "ok", "provider": "openai" if settings.openai_api_key else "extractive-local", "embeddings": "openai-text-embedding-3-small" if settings.openai_api_key else "hashed-lexical-offline"}


@app.post("/documents/upload")
def upload_document(file: UploadFile = File(...), user: dict = Depends(current_user)):
    body = file.file.read(settings.max_upload_bytes + 1)
    if len(body) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="File exceeds the 20 MB limit.")
    try:
        text, metadata = extract_text(file.filename or "", file.content_type or "", body)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"filename": file.filename, "characters": len(text), "metadata": metadata, "preview": text[:1500], "processing": "preview-only; upload through the authenticated private storage workflow to persist"}


@app.post("/documents/process")
def process_document(payload: ProcessRequest, user: dict = Depends(current_user)):
    db = admin_client()
    found = db.table("documents").select("*").eq("id", payload.document_id).eq("user_id", user["id"]).maybe_single().execute().data
    if not found:
        raise HTTPException(status_code=404, detail="Document not found.")
    db.table("documents").update({"status": "processing", "error_message": None, "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", payload.document_id).eq("user_id", user["id"]).execute()
    try:
        raw = db.storage.from_("learning-materials").download(found["storage_path"])
        text, metadata = extract_text(found["original_name"], found["mime_type"], raw)
        chunks = chunk_text(text)
        if not chunks:
            raise ValueError("No readable text was extracted from this file.")
        db.table("document_chunks").delete().eq("document_id", payload.document_id).eq("user_id", user["id"]).execute()
        vectors, embedding_mode = embed_many(chunks)
        rows = [{"document_id": payload.document_id, "user_id": user["id"], "chunk_index": i, "content": content, "embedding": vectors[i], "metadata": {"filename": found["original_name"], "embedding_mode": embedding_mode, **metadata}} for i, content in enumerate(chunks)]
        db.table("document_chunks").insert(rows).execute()
        db.table("documents").update({"status": "ready", "extracted_text": text, "metadata": metadata, "error_message": None, "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", payload.document_id).eq("user_id", user["id"]).execute()
        return {"document_id": payload.document_id, "status": "ready", "characters": len(text), "chunks": len(chunks), "embedding_mode": embedding_mode}
    except Exception as exc:
        db.table("documents").update({"status": "failed", "error_message": str(exc)[:500], "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", payload.document_id).eq("user_id", user["id"]).execute()
        raise HTTPException(status_code=422, detail="Document processing failed. Check document status and service configuration.") from exc


@app.post("/images/analyze")
def analyze_image(payload: ImageQuestion, user: dict = Depends(current_user)):
    if not settings.openai_api_key:
        raise HTTPException(status_code=503, detail="Image descriptions require OPENAI_API_KEY.")
    db = admin_client()
    document = db.table("documents").select("storage_path,original_name,mime_type,modality").eq("id", payload.document_id).eq("user_id", user["id"]).maybe_single().execute().data
    if not document or document["modality"] != "image":
        raise HTTPException(status_code=404, detail="Image not found.")
    content_type = document["mime_type"]
    if content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(status_code=415, detail="Supported vision formats are PNG, JPEG, and WebP.")
    raw = db.storage.from_("learning-materials").download(document["storage_path"])
    encoded = base64.b64encode(raw).decode("ascii")
    try:
        result = OpenAI(api_key=settings.openai_api_key).chat.completions.create(model=settings.openai_model, messages=[{"role": "user", "content": [{"type": "text", "text": payload.question}, {"type": "image_url", "image_url": {"url": f"data:{content_type};base64,{encoded}"}}]}])
        return {"description": result.choices[0].message.content or "No image description was returned.", "mode": "openai-vision", "filename": document["original_name"]}
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Configured vision provider is unavailable.") from exc


@app.post("/chat")
def chat(payload: ChatRequest, user: dict = Depends(current_user)):
    db = admin_client()
    owner = user["id"]
    if payload.conversation_id:
        conversation = db.table("conversations").select("id").eq("id", payload.conversation_id).eq("user_id", owner).maybe_single().execute().data
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        conversation_id = payload.conversation_id
    else:
        title = payload.question.strip()[:75]
        conversation = db.table("conversations").insert({"user_id": owner, "title": title}).execute().data[0]
        conversation_id = conversation["id"]
    query_vectors, query_embedding_mode = embed_many([payload.question])
    query_vector = query_vectors[0]
    chunk_query = db.table("document_chunks").select("id,document_id,content,embedding,metadata").eq("user_id", owner)
    if payload.document_ids:
        owned = db.table("documents").select("id").eq("user_id", owner).in_("id", payload.document_ids).execute().data
        allowed = [row["id"] for row in owned]
        if not allowed:
            raise HTTPException(status_code=404, detail="No selected documents were found.")
        chunk_query = chunk_query.in_("document_id", allowed)
    rows = chunk_query.limit(1000).execute().data or []
    compatible_rows = [row for row in rows if row["metadata"].get("embedding_mode") == query_embedding_mode]
    ranked = sorted(((cosine(query_vector, row["embedding"] or []), row) for row in compatible_rows), key=lambda item: item[0], reverse=True)
    hits = [(score, row) for score, row in ranked[:4] if score > 0]
    citations = [{"document_id": row["document_id"], "chunk_id": row["id"], "filename": row["metadata"].get("filename", "Learning material"), "excerpt": row["content"][:450], "score": round(score, 4)} for score, row in hits]
    history = db.table("messages").select("role,content").eq("conversation_id", conversation_id).eq("user_id", owner).order("created_at", desc=True).limit(8).execute().data or []
    prior_messages = [{"role": row["role"], "content": row["content"]} for row in reversed(history)]
    db.table("messages").insert({"conversation_id": conversation_id, "user_id": owner, "role": "user", "content": payload.question}).execute()
    if hits and settings.openai_api_key:
        context = "\n\n".join(f"[{i + 1}] {row['content']}" for i, (_, row) in enumerate(hits))
        try:
            completion = OpenAI(api_key=settings.openai_api_key).chat.completions.create(model=settings.openai_model, temperature=0.2, messages=[{"role": "system", "content": "You are a careful study tutor. Answer only using the provided excerpts. If they do not support an answer, say so. Cite supporting excerpt markers like [1]. Do not invent citations."}, *prior_messages, {"role": "user", "content": f"Question: {payload.question}\n\nExcerpts:\n{context}"}])
            answer = completion.choices[0].message.content or "The available material did not produce an answer."
            mode = "openai-grounded"
        except Exception:
            answer = "The configured AI provider is temporarily unavailable. Retrieved source excerpts are shown below; I have not generated an answer."
            mode = "retrieval-only-fallback"
    elif hits:
        answer = "Development mode: I retrieved the closest passages below. No language model is configured, so these excerpts are not a generated answer."
        mode = "retrieval-only-development"
    else:
        answer = "I couldn't find a matching passage in your processed materials. Try adding or processing a document that covers this topic."
        citations = []
        mode = "no-source"
    db.table("messages").insert({"conversation_id": conversation_id, "user_id": owner, "role": "assistant", "content": answer, "citations": citations}).execute()
    db.table("conversations").update({"updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", conversation_id).eq("user_id", owner).execute()
    return {"conversation_id": conversation_id, "answer": answer, "citations": citations, "mode": mode}


@app.get("/conversations")
def conversations(user: dict = Depends(current_user)):
    return admin_client().table("conversations").select("*").eq("user_id", user["id"]).order("updated_at", desc=True).execute().data


@app.get("/conversations/{conversation_id}/messages")
def messages(conversation_id: str, user: dict = Depends(current_user)):
    db = admin_client()
    owned = db.table("conversations").select("id").eq("id", conversation_id).eq("user_id", user["id"]).maybe_single().execute().data
    if not owned:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return db.table("messages").select("*").eq("conversation_id", conversation_id).eq("user_id", user["id"]).order("created_at").execute().data


@app.post("/study/generate")
def generate_study_material(payload: GenerateRequest, user: dict = Depends(current_user)):
    sentences = [part.strip() for part in payload.source_text.replace("\n", " ").split(". ") if len(part.strip()) > 35]
    if not sentences:
        raise HTTPException(status_code=422, detail="The supplied text is too short to generate study material.")
    if settings.openai_api_key:
        try:
            response = OpenAI(api_key=settings.openai_api_key).chat.completions.create(model=settings.openai_model, response_format={"type": "json_object"}, messages=[{"role": "system", "content": "Generate educational study materials only from source text. Return JSON matching the requested kind. Do not add unsupported facts."}, {"role": "user", "content": f"Kind: {payload.kind}; topic: {payload.topic}\nSource:\n{payload.source_text[:20000]}"}])
            output = response.choices[0].message.content or "{}"
            record = admin_client().table("learning_items").insert({"user_id": user["id"], "kind": payload.kind if payload.kind in {"flashcards", "quiz"} else "note", "title": f"{payload.kind.title()}: {payload.topic or "Study material"}", "detail": output, "metadata": {"generated": True, "mode": "openai", "topic": payload.topic}}).execute().data[0]
            return {"mode": "openai", "kind": payload.kind, "content": output, "saved_item_id": record["id"]}
        except Exception:
            pass
    if payload.kind == "summary":
        content = {"summary": " ".join(sentences[:5])}
    elif payload.kind == "concepts":
        content = {"concepts": sentences[:8]}
    elif payload.kind == "flashcards":
        content = {"cards": [{"front": f"Explain: {sentence[:90]}", "back": sentence} for sentence in sentences[:8]], "mode": "extractive practice prompts; no generative model configured"}
    elif payload.kind == "quiz":
        content = {"questions": [{"type": "short_answer", "question": f"In your own words, explain: {sentence[:120]}", "answer_key": sentence} for sentence in sentences[:6]], "mode": "source-derived practice prompts; review before assigning"}
    else:
        content = {"notes": sentences[:10]}
    record = admin_client().table("learning_items").insert({"user_id": user["id"], "kind": payload.kind if payload.kind in {"flashcards", "quiz"} else "note", "title": f"{payload.kind.title()}: {payload.topic or "Study material"}", "detail": json.dumps(content), "metadata": {"generated": True, "mode": "extractive-development", "topic": payload.topic}}).execute().data[0]
    return {"mode": "extractive-development", "kind": payload.kind, "content": content, "saved_item_id": record["id"]}


@app.get("/analytics/summary")
def analytics(user: dict = Depends(current_user)):
    db = admin_client()
    owner = user["id"]
    attempts = db.table("quiz_attempts").select("score,topic,created_at").eq("user_id", owner).order("created_at").execute().data or []
    events = db.table("study_events").select("event_type,topic,duration_minutes,created_at").eq("user_id", owner).order("created_at").execute().data or []
    items = db.table("learning_items").select("kind,title,progress,updated_at").eq("user_id", owner).execute().data or []
    accuracy = round(sum(float(item["score"]) for item in attempts) / len(attempts), 1) if attempts else None
    totals: dict[str, dict] = {}
    for attempt in attempts:
        topic = attempt["topic"]
        totals.setdefault(topic, {"attempts": 0, "scores": []})["scores"].append(float(attempt["score"]))
        totals[topic]["attempts"] += 1
    weak_topics = [{"topic": topic, "average_score": round(sum(entry["scores"]) / len(entry["scores"]), 1), "attempts": entry["attempts"]} for topic, entry in totals.items() if sum(entry["scores"]) / len(entry["scores"]) < 70]
    minutes = sum(int(event["duration_minutes"]) for event in events)
    return {"quiz_attempts": len(attempts), "average_accuracy": accuracy, "study_minutes": minutes, "weak_topics": weak_topics, "course_progress": [{"title": item["title"], "progress": item["progress"]} for item in items if item["kind"] == "course"], "activity": events}


@app.post("/analytics/quiz-attempt")
def record_quiz_attempt(payload: QuizAttemptInput, user: dict = Depends(current_user)):
    return admin_client().table("quiz_attempts").insert({"user_id": user["id"], **payload.model_dump()}).execute().data


@app.post("/analytics/study-event")
def record_study_event(payload: StudyEventInput, user: dict = Depends(current_user)):
    return admin_client().table("study_events").insert({"user_id": user["id"], **payload.model_dump()}).execute().data
