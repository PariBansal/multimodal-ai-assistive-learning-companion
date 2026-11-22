from io import BytesIO
from pathlib import Path

from docx import Document
from PIL import Image
from pypdf import PdfReader
from openai import OpenAI

from app.config import settings

from app.services.text import normalize_text


def extract_text(filename: str, content_type: str, body: bytes) -> tuple[str, dict]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf" or content_type == "application/pdf":
        reader = PdfReader(BytesIO(body))
        pages = [page.extract_text() or "" for page in reader.pages]
        return normalize_text("\n\n".join(pages)), {"pages": len(pages), "parser": "pypdf"}
    if suffix == ".docx":
        document = Document(BytesIO(body))
        paragraphs = [paragraph.text for paragraph in document.paragraphs]
        tables = ["\t".join(cell.text for cell in row.cells) for table in document.tables for row in table.rows]
        return normalize_text("\n".join([*paragraphs, *tables])), {"parser": "python-docx"}
    if suffix == ".txt":
        return normalize_text(body.decode("utf-8-sig")), {"parser": "utf-8"}
    if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
        try:
            import pytesseract
            image = Image.open(BytesIO(body)).convert("RGB")
            return normalize_text(pytesseract.image_to_string(image)), {"parser": "tesseract", "width": image.width, "height": image.height}
        except Exception as exc:
            raise RuntimeError("Image OCR unavailable. Install Tesseract OCR and pytesseract.") from exc
    if suffix in {".mp3", ".wav", ".m4a", ".ogg", ".webm"}:
        if not settings.openai_api_key:
            raise RuntimeError("Audio transcription needs OPENAI_API_KEY. The uploaded audio remains private and unprocessed.")
        try:
            result = OpenAI(api_key=settings.openai_api_key).audio.transcriptions.create(model="whisper-1", file=(filename, BytesIO(body), content_type or "application/octet-stream"))
            return normalize_text(result.text), {"parser": "openai-whisper-1", "modality": "audio"}
        except Exception as exc:
            raise RuntimeError("The configured speech transcription provider failed.") from exc
    raise ValueError("Supported formats: PDF, DOCX, TXT, PNG/JPG/WEBP, and configured MP3/WAV/M4A/OGG/WEBM audio.")
