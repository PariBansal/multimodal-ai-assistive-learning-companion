# LumenLearn

LumenLearn is a React/Supabase learning workspace with an optional Python FastAPI service for private document processing, OCR, audio transcription, retrieval-grounded tutoring, study material generation, and activity analytics.

## What is implemented

### Existing student application
- Supabase email/password registration and login; user profiles created by an auth trigger.
- Private learning items (courses, notes, practice materials, and study sessions), private object uploads, a responsive dashboard, and theme controls.
- Per-user row-level security on profiles, learning items, documents, document chunks, conversations, messages, quizzes, study events, and private storage.
- Password reset requests and a reset page that validates the Supabase recovery session before updating the password.

### AI service (`backend/`)
- Supabase access-token verification and server-only service-role client.
- Authenticated processing of private PDF, DOCX, and TXT files; text normalization, overlap chunking, metadata, processing state, and reprocessing.
- Image OCR through Tesseract when installed. Optional image description and diagram questions via configured OpenAI vision-capable model.
- Optional audio transcription via OpenAI Whisper (`whisper-1`). Transcripts are processed as source text and can be summarized or queried.
- Retrieval over user-owned chunks. OpenAI `text-embedding-3-small` is used when configured; otherwise deterministic hashed lexical vectors are used and explicitly labeled as non-semantic development retrieval.
- OpenAI-grounded tutoring only when source passages are retrieved. Answers include the actual passage citations. Without OpenAI, the service returns retrieved excerpts with a development-mode notice; with no matching source, it returns no citations and does not claim grounding.
- Persisted conversation and message history, source-based notes, summaries, concepts, short-answer prompts, and flashcard prompts.
- Quiz attempt and study activity recording, weak-topic indicators, course progress summaries, and teacher/admin API role gates.
- Teacher course creation/topic management and admin profile role listing/assignment endpoints.

## Known boundaries

This is not a claim that every element in the broader product vision is complete. The AI service is an initial modular implementation and needs deployment and provider configuration. Offline chunk vectors are lexical hashes, not a semantic embedding model. Without `OPENAI_API_KEY`, summaries and practice content are extractive prompts, not generative AI. OCR depends on the system Tesseract binary. Audio transcription and vision descriptions require OpenAI credentials. Browser-based course cards on the original dashboard remain a personal learning-items experience; the teacher course API has a minimal management interface. There is not yet a complete assignment/grading workflow, class roster and student review UI, calendar synchronization, text-to-speech, or production-grade job queue. Processing currently runs synchronously in FastAPI request workers and should move to a durable queue before high-volume use. No evaluation outcomes or model accuracy numbers are asserted.

## Architecture

- `src/`: Vite React application, Supabase auth/data/storage client, and typed FastAPI client.
- `backend/app/main.py`: FastAPI endpoints for document processing, RAG chat, image analysis, study material generation, teacher courses, admin role management, and activity analytics.
- `backend/app/services/`: parsers, embeddings, text chunking, and Supabase access.
- `backend/app/research/`: retrieval, citation, transcription/OCR, faithfulness proxy, and learning trend metric functions.
- `backend/tests/`: deterministic unit tests for normalization, chunking, local embeddings, ranking metrics, and text evaluation metrics.
- Supabase: Auth, Postgres, private Storage, and RLS. The schema is provisioned in the connected Supabase database; this project intentionally does not create or edit local Supabase migration files.

The browser uses only the Supabase publishable/anon key. The AI service verifies the user's bearer token with Supabase Auth, then uses a service-role key only on the server. Every service-role query is constrained by the verified caller's user ID. Teacher/admin actions additionally check the caller's `profiles.role`; course RLS enforces teacher ownership. A database trigger prevents authenticated users from changing their own role.

## Supabase resources

The connected project contains the original `profiles` and `learning_items` tables, plus `documents`, `document_chunks`, `conversations`, `messages`, `quiz_attempts`, `study_events`, `courses`, `enrollments`, and `course_topics`. All new tables have RLS enabled and explicit grants for the intended API roles. Private bucket `learning-materials` is restricted to user-ID-prefixed storage paths. A profile signup trigger copies the user's first name. New users default to student; administrator role assignment is protected and should only be performed by an existing administrator.

Add the deployed site's `/auth/callback` and `/reset-password` URLs to Supabase Auth redirect allow-list. The frontend uses the current app origin to construct callback links.

## Configuration and run modes

Copy `.env.example` to `.env` and supply the Supabase URL, anon/publishable key, and a **server-only** Supabase service-role key. Set `OPENAI_API_KEY` to enable OpenAI generation, embeddings, image analysis, and Whisper transcription. `OPENAI_MODEL` must name a model that supports the requested chat/vision features for your account. Configure `CORS_ORIGINS` with the exact trusted frontend origins. Never expose `SUPABASE_SERVICE_ROLE_KEY` or `OPENAI_API_KEY` to the browser or commit real values.

The frontend calls `VITE_AI_API_URL` (default `http://localhost:8000`). Run the AI service with Docker Compose from the repository root after providing `.env`. The API health endpoint is `/health`; interactive OpenAPI documentation is available at `/docs` on the local service. For a non-container installation, install `backend/requirements.txt` in Python 3.12 and run Uvicorn with `backend` as the import root. Install the Tesseract executable separately to enable image OCR.

Vite frontend dependencies remain managed by the existing project. No extra client-side secret is needed. If the AI service is not running, uploads remain stored privately and clearly report that processing could not run; they are not marked as processed.

## API summary

- `GET /health` — service/provider mode.
- `POST /documents/process` — process an already-uploaded, caller-owned Supabase document record.
- `POST /images/analyze` — provider-backed private image description/question.
- `POST /chat`, `GET /conversations`, `GET /conversations/{id}/messages` — source-grounded tutoring and history.
- `POST /study/generate` — generate and persist summary, notes, key concepts, flashcards, or short-answer practice from provided source text.
- `GET /analytics/summary`, `POST /analytics/quiz-attempt`, `POST /analytics/study-event` — record and calculate persisted activity signals.
- `GET/POST /courses`, `POST /courses/{id}/topics` — role-restricted course API.
- `GET /admin/users`, `PATCH /admin/users/{id}/role` — administrator-only user role tools.

All non-health endpoints require `Authorization: Bearer <Supabase access token>`. The service never trusts a user ID from the request body for ownership.

## Research evaluation

The deterministic metric functions include Recall@K, Precision@K, MRR, NDCG@K, citation precision, word error rate, token-overlap faithfulness proxy, and quiz-score change. These are evaluation utilities, not reported experiment results. Build a consented, versioned test set with expected relevant chunk IDs and human-verified answers before interpreting scores. Token overlap is not a substitute for expert faithfulness review; adaptive score change is not evidence of causal effectiveness. Log latency/resource metrics in an external experiment harness before publishing results.

## Tests

Backend tests live in `backend/tests/` and can run in an environment with the pinned backend dependencies. They test pure functions and do not contact Supabase or OpenAI. API integration, database RLS, live auth, upload, provider, OCR binary, and audio model tests require a configured deployment and have not been run in this workspace. Frontend TypeScript checks and the Vite production build are the available verified checks for this implementation turn; see the handoff message for their actual results.

## Deployment checklist

1. Provision the Supabase schema/policies and storage bucket in the connected project; never expose service-role credentials.
2. Configure Auth site URL and allow-listed callback/reset routes.
3. Configure backend secrets and CORS origins on the server/container platform.
4. Set `VITE_AI_API_URL` to the HTTPS backend origin.
5. Install Tesseract if OCR is required; configure OpenAI credentials only for requested provider features.
6. Use HTTPS, request-size limits, rate limits, secret rotation, backups, and a durable queue before production/high-volume use.
7. Promote an initial administrator through trusted database administration, not a student-facing client. Audit role changes.
