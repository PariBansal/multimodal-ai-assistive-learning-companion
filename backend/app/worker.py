import json
import logging
import time
from threading import Event, Thread
from datetime import datetime, timezone

from openai import OpenAI

from app.config import settings
from app.services.generation import generate_and_save
from app.services.jobs import claim, complete, fail
from app.services.pipeline import process_document
from app.services.store import admin_client

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("lumenlearn.worker")


def run_job(job: dict) -> dict:
    payload = job["payload"]
    user_id = job["user_id"]
    if job["job_type"] == "document_process":
        document_id = payload["document_id"]
        db = admin_client()
        db.table("documents").update({"status": "processing", "error_message": None}).eq("id", document_id).eq("user_id", user_id).execute()
        return process_document(user_id, document_id)
    if job["job_type"] == "study_generate":
        return generate_and_save(user_id, payload["source_text"], payload["kind"], payload.get("topic", ""), payload.get("difficulty", "medium"), payload.get("question_count", 10), payload.get("document_ids", []))
    if job["job_type"] == "text_to_speech":
        if not settings.openai_api_key:
            raise RuntimeError("Text-to-speech requires OPENAI_API_KEY. Use browser speech synthesis as the local fallback.")
        text = payload["text"]
        speech = OpenAI(api_key=settings.openai_api_key).audio.speech.create(model=settings.openai_tts_model, voice=settings.openai_tts_voice, input=text[:4000], response_format="mp3")
        path = f"{user_id}/generated-audio/{job['id']}.mp3"
        admin_client().storage.from_("learning-materials").upload(path, speech.content, {"content-type": "audio/mpeg", "upsert": "true"})
        record = admin_client().table("learning_items").insert({"user_id": user_id, "kind": "note", "title": "Spoken study text", "detail": text[:500], "metadata": {"generated_audio_path": path, "job_id": job["id"]}}).execute().data[0]
        return {"storage_path": path, "learning_item_id": record["id"], "format": "audio/mpeg", "voice": settings.openai_tts_voice}
    raise ValueError("Unsupported background job type.")


def _heartbeat(job_id: str, stop: Event) -> None:
    while not stop.wait(60):
        try:
            admin_client().table("processing_jobs").update({"locked_at": datetime.now(timezone.utc).isoformat()}).eq("id", job_id).eq("status", "processing").execute()
        except Exception:
            logger.exception(json.dumps({"event": "job_heartbeat_failed", "job_id": job_id}))


def run_worker(poll_seconds: float = 2.0) -> None:
    logger.info(json.dumps({"event": "worker_started", "poll_seconds": poll_seconds}))
    while True:
        try:
            job = claim()
            if not job:
                time.sleep(poll_seconds)
                continue
            logger.info(json.dumps({"event": "job_claimed", "job_id": job["id"], "job_type": job["job_type"], "attempt": job["attempts"]}))
            stop = Event()
            heartbeat = Thread(target=_heartbeat, args=(job["id"], stop), daemon=True)
            heartbeat.start()
            try:
                result = run_job(job)
                complete(job["id"], result)
                logger.info(json.dumps({"event": "job_completed", "job_id": job["id"], "job_type": job["job_type"]}))
            except Exception as exc:
                fail(job, exc)
                logger.exception(json.dumps({"event": "job_failed", "job_id": job["id"], "job_type": job["job_type"], "attempt": job["attempts"], "message": str(exc)[:500]}))
            finally:
                stop.set()
                heartbeat.join(timeout=2)
        except Exception:
            logger.exception("queue poll failed")
            time.sleep(min(30, poll_seconds * 5))


if __name__ == "__main__":
    run_worker()
