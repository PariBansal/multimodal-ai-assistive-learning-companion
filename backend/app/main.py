from datetime import datetime, timezone
import logging
from time import perf_counter
import base64
import json
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from openai import OpenAI
from pydantic import BaseModel, Field
from uuid import UUID

from app.config import settings
from app.services.parsers import extract_text
from app.services.jobs import enqueue, dedupe_text, get_owned_job, retry_failed, signed_audio_url
from app.services.embeddings import embed_many
from app.services.store import admin_client, verify_user
from app.services.text import citation_excerpt, clean_retrieval_passage, chunk_text, cosine, lexical_relevance

app = FastAPI(title="LumenLearn AI Services", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=settings.origins, allow_credentials=True, allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"])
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


class CourseEdit(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    published: bool | None = None


class CourseProgressInput(BaseModel):
    progress: int = Field(ge=0, le=100)


class EnrollmentInput(BaseModel):
    student_id: str


class AssignmentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=180)
    description: str = Field(default="", max_length=5000)
    due_at: datetime | None = None
    points: int = Field(default=100, ge=1, le=10000)


class MaterialLink(BaseModel):
    document_id: str


class SubmissionInput(BaseModel):
    content: str = Field(min_length=1, max_length=30000)


class GradeInput(BaseModel):
    score: float = Field(ge=0)
    feedback: str = Field(default="", max_length=10000)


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
    learning_item_id: UUID
    idempotency_key: UUID
    selected_answers: dict[str, str] = Field(default_factory=dict, max_length=50)
    duration_seconds: int | None = Field(default=None, ge=0, le=86400)


class StudyEventInput(BaseModel):
    event_type: str = Field(pattern="^(study_session|topic_completed|feedback)$")
    topic: str = Field(default="", max_length=200)
    duration_minutes: int = Field(default=0, ge=0, le=1440)
    outcome: dict = Field(default_factory=dict)


class SpeechRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class GenerateRequest(BaseModel):
    source_text: str = Field(default="", max_length=30000)
    kind: str = Field(pattern="^(summary|flashcards|quiz|notes|concepts)$")
    topic: str = Field(default="", max_length=300)
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    question_count: int = Field(default=10, ge=3, le=20)
    document_ids: list[UUID] = Field(default_factory=list, max_length=10)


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


@app.get("/courses/{course_id}/topics")
def get_course_topics(course_id: str, user: dict = Depends(current_user)):
    db = admin_client()
    accessible_course(db, course_id, user)
    return db.table("course_topics").select("*").eq("course_id", course_id).order("position").execute().data


@app.post("/courses/{course_id}/topics")
def add_course_topic(course_id: str, payload: TopicCreate, user: dict = Depends(current_user)):
    require_role(user["id"], {"teacher", "admin"})
    db = admin_client()
    course_query = db.table("courses").select("id").eq("id", course_id)
    if require_role(user["id"], {"teacher", "admin"}) != "admin":
        course_query = course_query.eq("teacher_id", user["id"])
    if not course_query.maybe_single().execute().data:
        raise HTTPException(status_code=404, detail="Course not found or not owned by this teacher.")
    return db.table("course_topics").insert({"course_id": course_id, **payload.model_dump()}).execute().data[0]


def accessible_course(db, course_id: str, user: dict) -> dict:
    course = db.table("courses").select("*").eq("id", course_id).maybe_single().execute().data
    if not course:
        raise HTTPException(status_code=404, detail="Course not found.")
    role = require_role(user["id"], {"student", "teacher", "admin"})
    if role == "admin" or (role == "teacher" and course["teacher_id"] == user["id"]):
        return course
    enrollment = db.table("enrollments").select("course_id").eq("course_id", course_id).eq("student_id", user["id"]).maybe_single().execute().data
    if not enrollment:
        raise HTTPException(status_code=403, detail="Enroll in this course to access its learning materials.")
    return course


@app.patch("/courses/{course_id}")
def edit_course(course_id: str, payload: CourseEdit, user: dict = Depends(current_user)):
    role = require_role(user["id"], {"teacher", "admin"})
    db = admin_client()
    query = db.table("courses").update({**payload.model_dump(exclude_unset=True), "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", course_id)
    if role != "admin":
        query = query.eq("teacher_id", user["id"])
    result = query.execute().data
    if not result:
        raise HTTPException(status_code=404, detail="Course not found or not owned by this teacher.")
    return result[0]


@app.delete("/courses/{course_id}")
def delete_course(course_id: str, user: dict = Depends(current_user)):
    role = require_role(user["id"], {"teacher", "admin"})
    query = admin_client().table("courses").delete().eq("id", course_id)
    if role != "admin":
        query = query.eq("teacher_id", user["id"])
    result = query.execute().data
    if not result:
        raise HTTPException(status_code=404, detail="Course not found or not owned by this teacher.")
    return {"deleted": True}


@app.post("/courses/{course_id}/enroll")
def enroll_in_course(course_id: str, user: dict = Depends(current_user)):
    if require_role(user["id"], {"student"}) != "student":
        raise HTTPException(status_code=403, detail="Student accounts only.")
    db = admin_client()
    course = db.table("courses").select("id,published").eq("id", course_id).maybe_single().execute().data
    if not course or not course["published"]:
        raise HTTPException(status_code=404, detail="Published course not found.")
    result = db.table("enrollments").upsert({"course_id": course_id, "student_id": user["id"]}, on_conflict="course_id,student_id").execute().data
    return result[0]


@app.post("/courses/{course_id}/progress")
def update_enrollment_progress(course_id: str, payload: CourseProgressInput, user: dict = Depends(current_user)):
    db = admin_client()
    enrollment = db.table("enrollments").update({"progress": payload.progress}).eq("course_id", course_id).eq("student_id", user["id"]).execute().data
    if not enrollment:
        raise HTTPException(status_code=404, detail="Enrollment not found.")
    return enrollment[0]


@app.get("/enrollments/mine")
def my_enrollments(user: dict = Depends(current_user)):
    rows = admin_client().table("enrollments").select("course_id,progress,enrolled_at").eq("student_id", user["id"]).order("enrolled_at", desc=True).execute().data or []
    db = admin_client()
    return [{**row, "course": db.table("courses").select("id,title,description,teacher_id").eq("id", row["course_id"]).maybe_single().execute().data} for row in rows]


@app.get("/courses/{course_id}/enrollments")
def course_enrollments(course_id: str, user: dict = Depends(current_user)):
    role = require_role(user["id"], {"teacher", "admin"})
    db = admin_client()
    query = db.table("enrollments").select("course_id,student_id,progress,enrolled_at").eq("course_id", course_id)
    if role != "admin":
        course = db.table("courses").select("id").eq("id", course_id).eq("teacher_id", user["id"]).maybe_single().execute().data
        if not course:
            raise HTTPException(status_code=404, detail="Course not found.")
    return query.order("enrolled_at").execute().data


@app.get("/courses/{course_id}/materials")
def list_course_materials(course_id: str, user: dict = Depends(current_user)):
    db = admin_client()
    accessible_course(db, course_id, user)
    links = db.table("course_materials").select("document_id,created_at").eq("course_id", course_id).execute().data or []
    if not links:
        return []
    documents = db.table("documents").select("id,original_name,mime_type,size_bytes,status,modality,created_at").in_("id", [row["document_id"] for row in links]).execute().data or []
    return documents


@app.post("/courses/{course_id}/materials")
def link_course_material(course_id: str, payload: MaterialLink, user: dict = Depends(current_user)):
    role = require_role(user["id"], {"teacher", "admin"})
    db = admin_client()
    course_query = db.table("courses").select("id").eq("id", course_id)
    if role != "admin":
        course_query = course_query.eq("teacher_id", user["id"])
    if not course_query.maybe_single().execute().data:
        raise HTTPException(status_code=404, detail="Course not found or not owned by this teacher.")
    document = db.table("documents").select("id").eq("id", payload.document_id).eq("user_id", user["id"]).maybe_single().execute().data
    if not document:
        raise HTTPException(status_code=404, detail="Upload a document to your own library before linking it.")
    return db.table("course_materials").upsert({"course_id": course_id, "document_id": payload.document_id, "teacher_id": user["id"]}, on_conflict="course_id,document_id").execute().data[0]


@app.get("/courses/{course_id}/materials/{document_id}/url")
def course_material_url(course_id: str, document_id: str, user: dict = Depends(current_user)):
    db = admin_client()
    accessible_course(db, course_id, user)
    link = db.table("course_materials").select("document_id").eq("course_id", course_id).eq("document_id", document_id).maybe_single().execute().data
    if not link:
        raise HTTPException(status_code=404, detail="Course material not found.")
    document = db.table("documents").select("storage_path,original_name").eq("id", document_id).maybe_single().execute().data
    signed = db.storage.from_("learning-materials").create_signed_url(document["storage_path"], 300)
    return {"filename": document["original_name"], "url": signed.get("signedURL") or signed.get("signedUrl") or ""}


@app.delete("/courses/{course_id}/enrollments/{student_id}")
def remove_course_enrollment(course_id: str, student_id: str, user: dict = Depends(current_user)):
    role = require_role(user["id"], {"teacher", "admin"})
    db = admin_client()
    course_query = db.table("courses").select("id").eq("id", course_id)
    if role != "admin":
        course_query = course_query.eq("teacher_id", user["id"])
    if not course_query.maybe_single().execute().data:
        raise HTTPException(status_code=404, detail="Course not found or not owned by this teacher.")
    db.table("enrollments").delete().eq("course_id", course_id).eq("student_id", student_id).execute()
    return {"removed": True}


@app.post("/courses/{course_id}/assignments")
def create_assignment(course_id: str, payload: AssignmentCreate, user: dict = Depends(current_user)):
    role = require_role(user["id"], {"teacher", "admin"})
    db = admin_client()
    course_query = db.table("courses").select("id").eq("id", course_id)
    if role != "admin":
        course_query = course_query.eq("teacher_id", user["id"])
    if not course_query.maybe_single().execute().data:
        raise HTTPException(status_code=404, detail="Course not found or not owned by this teacher.")
    return db.table("assignments").insert({"course_id": course_id, "teacher_id": user["id"], **payload.model_dump()}).execute().data[0]


@app.get("/courses/{course_id}/assignments")
def list_course_assignments(course_id: str, user: dict = Depends(current_user)):
    db = admin_client()
    accessible_course(db, course_id, user)
    return db.table("assignments").select("*").eq("course_id", course_id).order("created_at", desc=True).execute().data


@app.get("/assignments/mine")
def my_assignments(user: dict = Depends(current_user)):
    db = admin_client()
    enrollments = db.table("enrollments").select("course_id").eq("student_id", user["id"]).execute().data or []
    course_ids = [row["course_id"] for row in enrollments]
    if not course_ids:
        return []
    assignments = db.table("assignments").select("*").in_("course_id", course_ids).order("due_at").execute().data or []
    submissions = db.table("submissions").select("assignment_id,status,score,feedback,submitted_at").eq("student_id", user["id"]).execute().data or []
    by_assignment = {row["assignment_id"]: row for row in submissions}
    return [{**item, "submission": by_assignment.get(item["id"])} for item in assignments]


@app.post("/assignments/{assignment_id}/submissions")
def submit_assignment(assignment_id: str, payload: SubmissionInput, user: dict = Depends(current_user)):
    db = admin_client()
    assignment = db.table("assignments").select("id,course_id,due_at").eq("id", assignment_id).maybe_single().execute().data
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found.")
    accessible_course(db, assignment["course_id"], user)
    if assignment["due_at"] and datetime.fromisoformat(assignment["due_at"].replace("Z", "+00:00")) < datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="The assignment deadline has passed.")
    prior = db.table("submissions").select("status").eq("assignment_id", assignment_id).eq("student_id", user["id"]).maybe_single().execute().data
    if prior and prior["status"] == "graded":
        raise HTTPException(status_code=409, detail="A graded submission cannot be replaced.")
    result = db.table("submissions").upsert({"assignment_id": assignment_id, "student_id": user["id"], "content": payload.content, "status": "submitted", "score": None, "feedback": None, "submitted_at": datetime.now(timezone.utc).isoformat(), "updated_at": datetime.now(timezone.utc).isoformat()}, on_conflict="assignment_id,student_id").execute().data
    return result[0]


@app.get("/courses/{course_id}/submissions")
def review_submissions(course_id: str, assignment_id: str | None = None, user: dict = Depends(current_user)):
    role = require_role(user["id"], {"teacher", "admin"})
    db = admin_client()
    course_query = db.table("courses").select("id").eq("id", course_id)
    if role != "admin":
        course_query = course_query.eq("teacher_id", user["id"])
    if not course_query.maybe_single().execute().data:
        raise HTTPException(status_code=404, detail="Course not found or not owned by this teacher.")
    assignments = db.table("assignments").select("id").eq("course_id", course_id).execute().data or []
    ids = [row["id"] for row in assignments]
    if assignment_id and assignment_id not in ids:
        raise HTTPException(status_code=404, detail="Assignment not found in this course.")
    if assignment_id:
        ids = [assignment_id]
    if not ids:
        return []
    return db.table("submissions").select("*").in_("assignment_id", ids).order("submitted_at", desc=True).execute().data


@app.patch("/submissions/{submission_id}/grade")
def grade_submission(submission_id: str, payload: GradeInput, user: dict = Depends(current_user)):
    role = require_role(user["id"], {"teacher", "admin"})
    db = admin_client()
    submission = db.table("submissions").select("id,assignment_id").eq("id", submission_id).maybe_single().execute().data
    if not submission:
        raise HTTPException(status_code=404, detail="Submission not found.")
    assignment = db.table("assignments").select("id,course_id,points").eq("id", submission["assignment_id"]).maybe_single().execute().data
    course_query = db.table("courses").select("id").eq("id", assignment["course_id"])
    if role != "admin":
        course_query = course_query.eq("teacher_id", user["id"])
    if not course_query.maybe_single().execute().data:
        raise HTTPException(status_code=404, detail="Submission is not for a course you manage.")
    if payload.score > assignment["points"]:
        raise HTTPException(status_code=422, detail="Score cannot exceed the assignment points.")
    result = db.table("submissions").update({"score": payload.score, "feedback": payload.feedback, "status": "graded", "graded_at": datetime.now(timezone.utc).isoformat(), "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", submission_id).execute().data
    return result[0]


@app.get("/courses/{course_id}/analytics")
def teacher_course_analytics(course_id: str, user: dict = Depends(current_user)):
    role = require_role(user["id"], {"teacher", "admin"})
    db = admin_client()
    course_query = db.table("courses").select("id,title").eq("id", course_id)
    if role != "admin":
        course_query = course_query.eq("teacher_id", user["id"])
    course = course_query.maybe_single().execute().data
    if not course:
        raise HTTPException(status_code=404, detail="Course not found or not owned by this teacher.")
    enrollments = db.table("enrollments").select("student_id,progress").eq("course_id", course_id).execute().data or []
    assignments = db.table("assignments").select("id,points").eq("course_id", course_id).execute().data or []
    assignment_ids = [row["id"] for row in assignments]
    submissions = db.table("submissions").select("student_id,assignment_id,score,status").in_("assignment_id", assignment_ids).execute().data if assignment_ids else []
    graded = [row for row in (submissions or []) if row["score"] is not None]
    return {"course": course, "enrollment_count": len(enrollments), "average_progress": round(sum(row["progress"] for row in enrollments) / len(enrollments), 1) if enrollments else None, "assignment_count": len(assignments), "submission_count": len(submissions or []), "graded_count": len(graded), "average_assignment_score": round(sum(float(row["score"]) for row in graded) / len(graded), 1) if graded else None}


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
    document = db.table("documents").select("id").eq("id", payload.document_id).eq("user_id", user["id"]).maybe_single().execute().data
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")
    job = enqueue(user["id"], "document_process", {"document_id": payload.document_id}, f"document:{payload.document_id}")
    db.table("documents").update({"status": "processing", "error_message": None, "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", payload.document_id).eq("user_id", user["id"]).execute()
    return {"job_id": job["id"], "status": job["status"]}


@app.get("/jobs/{job_id}")
def job_status(job_id: str, user: dict = Depends(current_user)):
    job = get_owned_job(user["id"], job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    result = job.get("result") or {}
    if job["status"] == "completed" and result.get("storage_path"):
        result = {**result, "audio_url": signed_audio_url(result["storage_path"])}
    return {"id": job["id"], "job_type": job["job_type"], "status": job["status"], "attempts": job["attempts"], "max_attempts": job["max_attempts"], "error_message": job["error_message"], "result": result}


@app.post("/jobs/{job_id}/retry")
def retry_job(job_id: str, user: dict = Depends(current_user)):
    job = get_owned_job(user["id"], job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    if job["status"] != "failed":
        raise HTTPException(status_code=409, detail="Only failed jobs can be retried.")
    retried = retry_failed(job)
    return {"id": retried["id"], "status": retried["status"]}


@app.post("/admin/jobs/{job_id}/retry")
def admin_retry_job(job_id: str, user: dict = Depends(current_user)):
    require_role(user["id"], {"admin"})
    job = admin_client().table("processing_jobs").select("*").eq("id", job_id).maybe_single().execute().data
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    if job["status"] != "failed":
        raise HTTPException(status_code=409, detail="Only failed jobs can be retried.")
    result = retry_failed(job)
    return {"id": result["id"], "status": result["status"]}


@app.get("/admin/analytics")
def admin_analytics(user: dict = Depends(current_user)):
    require_role(user["id"], {"admin"})
    db = admin_client()
    tables = ("profiles", "courses", "enrollments", "documents", "assignments", "submissions", "processing_jobs")
    counts = {}
    for table in tables:
        counts[table] = db.table(table).select("id", count="exact", head=True).execute().count or 0
    return {"counts": counts}


@app.get("/admin/jobs")
def admin_jobs(user: dict = Depends(current_user)):
    require_role(user["id"], {"admin"})
    return admin_client().table("processing_jobs").select("id,user_id,job_type,status,attempts,max_attempts,error_message,created_at,updated_at").order("created_at", desc=True).limit(200).execute().data


@app.post("/tts")
def enqueue_speech(payload: SpeechRequest, user: dict = Depends(current_user)):
    if not settings.openai_api_key:
        raise HTTPException(status_code=503, detail="Hosted speech is not configured; use the accessible browser speech fallback.")
    job = enqueue(user["id"], "text_to_speech", {"text": payload.text}, f"tts:{dedupe_text(payload.text)}")
    return {"job_id": job["id"], "status": job["status"]}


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
    try:
        query_vectors, query_embedding_mode = embed_many([payload.question])
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail="The configured embedding provider is unavailable. Try again after it recovers.") from exc
    query_vector = query_vectors[0]
    chunk_query = db.table("document_chunks").select("id,document_id,content,embedding,metadata").eq("user_id", owner)
    if payload.document_ids:
        owned = db.table("documents").select("id").eq("user_id", owner).in_("id", payload.document_ids).execute().data
        allowed = [row["id"] for row in owned]
        if not allowed:
            raise HTTPException(status_code=404, detail="No selected documents were found.")
        chunk_query = chunk_query.in_("document_id", allowed)
    rows = chunk_query.limit(1000).execute().data or []
    compatible_rows = []
    seen_passages = set()
    for row in rows:
        if row["metadata"].get("embedding_mode") != query_embedding_mode:
            continue
        passage = clean_retrieval_passage(row["content"])
        if not passage:
            continue
        filename = row["metadata"].get("filename", "Learning material")
        passage_key = (filename, passage)
        if passage_key in seen_passages:
            continue
        seen_passages.add(passage_key)
        compatible_rows.append({**row, "retrieval_content": passage})
    if query_embedding_mode == "hashed-lexical-offline":
        corpus = [row["retrieval_content"] for row in compatible_rows]
        ranked = sorted(((lexical_relevance(payload.question, row["retrieval_content"], corpus), row) for row in compatible_rows), key=lambda item: item[0], reverse=True)
        minimum_score = 0.35
    else:
        ranked = sorted(((cosine(query_vector, row["embedding"] or []), row) for row in compatible_rows), key=lambda item: item[0], reverse=True)
        minimum_score = 0.25
    hits = [(score, row) for score, row in ranked[:4] if score > minimum_score]
    citations = [{"document_id": row["document_id"], "chunk_id": row["id"], "filename": row["metadata"].get("filename", "Learning material"), "excerpt": citation_excerpt(row["retrieval_content"], payload.question), "score": round(score, 4)} for score, row in hits]
    history = db.table("messages").select("role,content").eq("conversation_id", conversation_id).eq("user_id", owner).order("created_at", desc=True).limit(8).execute().data or []
    prior_messages = [{"role": row["role"], "content": row["content"]} for row in reversed(history)]
    db.table("messages").insert({"conversation_id": conversation_id, "user_id": owner, "role": "user", "content": payload.question}).execute()
    if hits and settings.openai_api_key:
        context = "\n\n".join(f"[{i + 1}] {row['retrieval_content']}" for i, (_, row) in enumerate(hits))
        try:
            completion = OpenAI(api_key=settings.openai_api_key).chat.completions.create(model=settings.openai_model, temperature=0.2, messages=[{"role": "system", "content": "You are a careful study tutor. Answer only using the provided excerpts. If they do not support an answer, say so. Cite supporting excerpt markers like [1]. Do not invent citations."}, *prior_messages, {"role": "user", "content": f"Question: {payload.question}\n\nExcerpts:\n{context}"}])
            answer = completion.choices[0].message.content or "The available material did not produce an answer."
            mode = "openai-grounded"
        except Exception:
            answer = "The configured AI provider is temporarily unavailable. Retrieved source excerpts are shown below; I have not generated an answer."
            mode = "retrieval-only-fallback"
    elif hits:
        answer = "Development retrieval only: OPENAI_API_KEY is not configured on the backend, so this is not an AI-generated answer. The matching source passages are shown below."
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
    db = admin_client()
    source_text = payload.source_text.strip()
    if payload.document_ids:
        docs = db.table("documents").select("id,extracted_text,status").eq("user_id", user["id"]).in_("id", [str(item) for item in payload.document_ids]).execute().data or []
        if len(docs) != len(payload.document_ids) or any(doc["status"] != "ready" or not doc.get("extracted_text") for doc in docs):
            raise HTTPException(status_code=400, detail="Every selected document must be processed and owned by your account.")
        source_text = (source_text + "\n\n" + "\n\n".join(doc["extracted_text"] for doc in docs)).strip()
    if len(source_text) < 30:
        raise HTTPException(status_code=422, detail="Provide at least 30 characters of source text or select processed study documents.")
    source_text = source_text[:30000]
    job_payload = payload.model_dump(mode="json")
    job_payload["source_text"] = source_text
    job_payload["document_ids"] = [str(item) for item in payload.document_ids]
    key = dedupe_text(payload.kind, payload.topic, payload.difficulty, str(payload.question_count), source_text)
    job = enqueue(user["id"], "study_generate", job_payload, f"study:{key}")
    return {"job_id": job["id"], "status": job["status"]}


@app.get("/analytics/summary")
def analytics(user: dict = Depends(current_user)):
    db = admin_client()
    owner = user["id"]
    attempts = db.table("quiz_attempts").select("id,score,topic,difficulty,total_questions,correct_count,incorrect_count,unanswered_count,created_at,duration_seconds,answers").eq("user_id", owner).eq("completed", True).order("created_at").execute().data or []
    events = db.table("study_events").select("event_type,topic,duration_minutes,created_at").eq("user_id", owner).order("created_at").execute().data or []
    items = db.table("learning_items").select("kind,title,progress,updated_at").eq("user_id", owner).execute().data or []
    accuracy = round(sum(float(item["score"]) for item in attempts) / len(attempts), 1) if attempts else None
    topic_totals: dict[str, dict] = {}
    difficulty_totals: dict[str, dict] = {}
    daily: dict[str, list[float]] = {}
    for attempt in attempts:
        score = float(attempt["score"])
        topic = attempt["topic"] or "General"
        topic_totals.setdefault(topic, {"attempts": 0, "scores": [], "correct": 0, "incorrect": 0})
        topic_totals[topic]["attempts"] += 1
        topic_totals[topic]["scores"].append(score)
        topic_totals[topic]["correct"] += int(attempt.get("correct_count") or 0)
        topic_totals[topic]["incorrect"] += int(attempt.get("incorrect_count") or 0)
        difficulty = attempt.get("difficulty") or "medium"
        difficulty_totals.setdefault(difficulty, {"attempts": 0, "scores": [], "correct": 0, "total": 0})
        difficulty_totals[difficulty]["attempts"] += 1
        difficulty_totals[difficulty]["scores"].append(score)
        difficulty_totals[difficulty]["correct"] += int(attempt.get("correct_count") or 0)
        difficulty_totals[difficulty]["total"] += int(attempt.get("total_questions") or 0)
        daily.setdefault(attempt["created_at"][:10], []).append(score)
    topics = [{"topic": topic, "average_score": round(sum(data["scores"]) / len(data["scores"]), 1), "attempts": data["attempts"], "correct": data["correct"], "incorrect": data["incorrect"]} for topic, data in topic_totals.items()]
    strong_topics = [row for row in topics if row["average_score"] >= 80]
    weak_topics = [row for row in topics if row["average_score"] < 70]
    difficulty_accuracy = [{"difficulty": difficulty, "attempts": data["attempts"], "accuracy": round(data["correct"] / data["total"] * 100, 1) if data["total"] else None} for difficulty, data in difficulty_totals.items()]
    recent = [{"id": row["id"], "topic": row["topic"], "difficulty": row.get("difficulty") or "medium", "score": float(row["score"]), "total_questions": row["total_questions"], "correct_count": row.get("correct_count", 0), "incorrect_count": row.get("incorrect_count", 0), "unanswered_count": row.get("unanswered_count", 0), "created_at": row["created_at"]} for row in attempts[-10:][::-1]]
    progress = [{"date": date, "score": round(sum(scores) / len(scores), 1), "attempts": len(scores)} for date, scores in sorted(daily.items())]
    recommendations = [{"topic": row["topic"], "reason": f"Your average is {row['average_score']}% across {row['attempts']} completed quizzes.", "suggestion": "Try a short, easy practice quiz on this topic, then revisit the questions you missed."} for row in sorted(weak_topics, key=lambda row: row["average_score"])[:3]]
    minutes = sum(int(event["duration_minutes"]) for event in events)
    return {"quiz_attempts": len(attempts), "average_accuracy": accuracy, "best_score": max((float(row["score"]) for row in attempts), default=None), "correct_answers": sum(int(row.get("correct_count") or 0) for row in attempts), "incorrect_answers": sum(int(row.get("incorrect_count") or 0) for row in attempts), "unanswered_questions": sum(int(row.get("unanswered_count") or 0) for row in attempts), "study_minutes": minutes, "topics": topics, "strong_topics": strong_topics, "weak_topics": weak_topics, "difficulty_accuracy": difficulty_accuracy, "progress_over_time": progress, "recommendations": recommendations, "recent_attempts": recent, "course_progress": [{"title": item["title"], "progress": item["progress"]} for item in items if item["kind"] == "course"], "activity": events}


def _attempt_matches_submission(attempt: dict, payload: QuizAttemptInput) -> bool:
    if attempt.get("learning_item_id") != str(payload.learning_item_id):
        return False
    saved_answers = {
        answer["question_id"]: answer["selected_answer"]
        for answer in attempt.get("answers", [])
        if answer.get("selected_answer") is not None
    }
    return saved_answers == payload.selected_answers


@app.post("/analytics/quiz-attempt")
def record_quiz_attempt(payload: QuizAttemptInput, user: dict = Depends(current_user)):
    db = admin_client()
    owner = user["id"]
    key = str(payload.idempotency_key)
    existing = db.table("quiz_attempts").select("*").eq("user_id", owner).eq("idempotency_key", key).maybe_single().execute().data
    if existing:
        if not _attempt_matches_submission(existing, payload):
            raise HTTPException(status_code=409, detail="This idempotency key was already used for a different quiz submission.")
        return existing
    item = db.table("learning_items").select("id,kind,title,detail,metadata").eq("id", str(payload.learning_item_id)).eq("user_id", owner).maybe_single().execute().data
    if not item or item["kind"] != "quiz":
        raise HTTPException(status_code=404, detail="Quiz not found.")
    key_row = db.table("quiz_answer_keys").select("answer_key").eq("learning_item_id", str(payload.learning_item_id)).eq("user_id", owner).maybe_single().execute().data
    if not key_row:
        raise HTTPException(status_code=409, detail="This quiz has no verified answer key and cannot be scored.")
    try:
        quiz = json.loads(item["detail"])
        questions = quiz["questions"]
        answer_key = {row["question_id"]: row for row in key_row["answer_key"]}
        if not questions or len(questions) != len(answer_key) or len(questions) > 50:
            raise ValueError("Question and answer-key counts do not match.")
        question_ids = {question["question_id"] for question in questions}
        if len(question_ids) != len(questions):
            raise ValueError("Quiz question IDs must be unique.")
        if not set(payload.selected_answers).issubset(question_ids):
            raise HTTPException(status_code=422, detail="A submitted answer refers to a question that is not in this quiz.")
        reviews = []
        correct = incorrect = unanswered = 0
        for question in questions:
            question_id = question["question_id"]
            answer = answer_key.get(question_id)
            if not answer:
                raise ValueError("A question is missing its verified answer key.")
            choice_ids = {choice["id"] for choice in question["choices"]}
            if answer["correct_answer"] not in choice_ids:
                raise ValueError("A quiz answer key does not match its choices.")
            selected = payload.selected_answers.get(question_id)
            if selected is not None and selected not in choice_ids:
                raise HTTPException(status_code=422, detail="A selected answer is not one of the available choices.")
            is_correct = selected == answer["correct_answer"] if selected is not None else None
            if is_correct is True:
                correct += 1
            elif is_correct is False:
                incorrect += 1
            else:
                unanswered += 1
            reviews.append({"question_id": question_id, "prompt": question["prompt"], "choices": question["choices"], "selected_answer": selected, "correct_answer": answer["correct_answer"], "is_correct": is_correct, "explanation": answer["explanation"]})
    except HTTPException:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=409, detail="This quiz does not have a complete, valid answer key.") from exc
    total = len(reviews)
    score = round(correct / total * 100, 2)
    metadata = item.get("metadata") or {}
    attempt = {"user_id": owner, "learning_item_id": str(payload.learning_item_id), "topic": metadata.get("topic") or "General", "difficulty": metadata.get("difficulty") or "medium", "score": score, "total_questions": total, "correct_count": correct, "incorrect_count": incorrect, "unanswered_count": unanswered, "duration_seconds": payload.duration_seconds, "idempotency_key": key, "completed": True, "answers": reviews}
    try:
        return db.table("quiz_attempts").insert(attempt).execute().data[0]
    except Exception as exc:
        retry = db.table("quiz_attempts").select("*").eq("user_id", owner).eq("idempotency_key", key).maybe_single().execute().data
        if retry:
            if not _attempt_matches_submission(retry, payload):
                raise HTTPException(status_code=409, detail="This idempotency key was already used for a different quiz submission.") from exc
            return retry
        raise HTTPException(status_code=500, detail="Quiz submission could not be saved. Please retry the same submission.") from exc


@app.post("/analytics/study-event")
def record_study_event(payload: StudyEventInput, user: dict = Depends(current_user)):
    return admin_client().table("study_events").insert({"user_id": user["id"], **payload.model_dump()}).execute().data
