from datetime import datetime, timedelta, timezone
import hashlib

from app.services.store import admin_client


def enqueue(user_id: str, job_type: str, payload: dict, dedupe_key: str) -> dict:
    response = admin_client().rpc("enqueue_processing_job", {"p_user_id": user_id, "p_job_type": job_type, "p_payload": payload, "p_dedupe_key": dedupe_key}).execute()
    job_id = response.data
    if isinstance(job_id, list):
        job_id = job_id[0]
    job_id = str(job_id)
    job = admin_client().table("processing_jobs").select("id,status,attempts,max_attempts,created_at").eq("id", job_id).eq("user_id", user_id).single().execute().data
    return job


def dedupe_text(*parts: str) -> str:
    return hashlib.sha256("\x00".join(parts).encode("utf-8")).hexdigest()


def claim() -> dict | None:
    result = admin_client().rpc("claim_processing_job", {"p_lease_seconds": 1200}).execute().data
    if not result:
        return None
    return result[0] if isinstance(result, list) else result


def complete(job_id: str, result: dict) -> None:
    admin_client().table("processing_jobs").update({"status": "completed", "result": result, "error_message": None, "locked_at": None, "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", job_id).execute()


def fail(job: dict, exc: Exception) -> None:
    db = admin_client()
    attempts = int(job["attempts"])
    exhausted = attempts >= int(job["max_attempts"])
    backoff = min(900, 15 * (2 ** max(attempts - 1, 0)))
    values = {"status": "failed" if exhausted else "queued", "error_message": f"{type(exc).__name__}: {exc}"[:800], "locked_at": None, "updated_at": datetime.now(timezone.utc).isoformat()}
    if not exhausted:
        values["available_at"] = (datetime.now(timezone.utc) + timedelta(seconds=backoff)).isoformat()
    db.table("processing_jobs").update(values).eq("id", job["id"]).execute()
    if job["job_type"] == "document_process" and exhausted:
        document_id = job["payload"].get("document_id")
        if document_id:
            db.table("documents").update({"status": "failed", "error_message": str(exc)[:500], "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", document_id).eq("user_id", job["user_id"]).execute()


def get_owned_job(user_id: str, job_id: str) -> dict | None:
    return admin_client().table("processing_jobs").select("*").eq("user_id", user_id).eq("id", job_id).maybe_single().execute().data


def retry_failed(job: dict) -> dict:
    return admin_client().table("processing_jobs").update({"status": "queued", "attempts": 0, "error_message": None, "result": None, "available_at": datetime.now(timezone.utc).isoformat(), "locked_at": None, "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", job["id"]).eq("status", "failed").execute().data[0]


def signed_audio_url(path: str) -> str:
    result = admin_client().storage.from_("learning-materials").create_signed_url(path, 300)
    return result.get("signedURL") or result.get("signedUrl") or ""
