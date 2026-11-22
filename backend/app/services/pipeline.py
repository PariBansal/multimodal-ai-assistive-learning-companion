from datetime import datetime, timezone

from app.services.embeddings import embed_many
from app.services.parsers import extract_text
from app.services.store import admin_client
from app.services.text import chunk_text


def process_document(user_id: str, document_id: str) -> dict:
    db = admin_client()
    document = db.table("documents").select("*").eq("id", document_id).eq("user_id", user_id).maybe_single().execute().data
    if not document:
        raise ValueError("Document not found for this user.")
    raw = db.storage.from_("learning-materials").download(document["storage_path"])
    text, parser_metadata = extract_text(document["original_name"], document["mime_type"], raw)
    chunks = chunk_text(text)
    if not chunks:
        raise ValueError("No readable text was extracted from this file.")
    vectors, embedding_mode = embed_many(chunks)
    db.table("document_chunks").delete().eq("document_id", document_id).eq("user_id", user_id).execute()
    chunk_rows = [{"document_id": document_id, "user_id": user_id, "chunk_index": index, "content": content, "embedding": vectors[index], "metadata": {"filename": document["original_name"], "embedding_mode": embedding_mode, **parser_metadata}} for index, content in enumerate(chunks)]
    for start in range(0, len(chunk_rows), 100):
        db.table("document_chunks").insert(chunk_rows[start:start + 100]).execute()
    db.table("documents").update({"status": "ready", "extracted_text": text, "metadata": parser_metadata, "error_message": None, "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", document_id).eq("user_id", user_id).execute()
    return {"document_id": document_id, "status": "ready", "characters": len(text), "chunks": len(chunks), "embedding_mode": embedding_mode}
