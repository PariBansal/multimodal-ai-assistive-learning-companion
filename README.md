# LumenLearn

LumenLearn is an existing React/Supabase learning workspace with an optional FastAPI service. This repository extends the existing application rather than replacing it. Provider-backed features are only enabled when their server credentials and binaries are configured; offline fallbacks are labeled as development modes.

## Implemented workflows

### Learner
- Existing email/password signup, login, logout, reset-link, and password-update flows remain in place.
- Upload private study files, enqueue persistent parsing/OCR/transcription/embedding work, and inspect completion or failure through the job status API.
- Ask retrieval-grounded questions over owned materials, view returned source citations, and save generated study materials.
- Browse published courses, enroll, link course resources through short-lived signed URLs, update course progress, submit work before deadlines, and view saved grades/feedback.
- Review persisted quiz-attempt and study-event analytics. Weekly dashboard totals use recorded activity rather than sample data.
- Read a tutor response using hosted TTS when configured, or the browser's local speech-synthesis voice when hosted speech is unavailable.

### Teacher
- Create, edit, publish/unpublish courses, organize topics, and link teacher-owned private documents as course materials.
- Review a roster, remove enrollments, create assignments with deadlines and point values, inspect submissions, grade, and save feedback.
- View persisted enrollment progress and assignment-performance totals for managed courses.

### Administrator
- Manage user roles through authenticated server checks and inspect platform-wide database record counts and recent background-job states.
- Retry terminal failed jobs through a role-gated endpoint.

## Durable processing

`public.processing_jobs` is a Supabase/Postgres-backed queue with `queued`, `processing`, `completed`, and `failed` states, owner scoping, results, bounded retry counts, exponential retry delay, failure messages, and a partial unique index that prevents duplicate active work for the same user/type/key. The enqueue RPC is idempotent while work is active. A separate polling worker claims work atomically using `FOR UPDATE SKIP LOCKED`; worker leases are periodically heartbeated. A stopped worker's expired lease is eligible for recovery after 20 minutes. No Redis broker or local ephemeral queue is required.

The queue handles document extraction, OCR-ready image processing, audio transcription, chunk embedding/persistence, study-material generation, and configured speech generation. PDF/DOCX/TXT/image/audio processing shares the existing parser/embedding pipeline. If an operation repeatedly fails, the terminal error is saved for the user and administrator. Hosted TTS outputs are stored in the private `learning-materials` bucket and are returned only through a five-minute signed URL.

### Local backend and worker

The Vite preview is configured for port 8080; API calls default to `http://localhost:8000`. FastAPI is a separate Python service and is not started by Vite/Dyad's frontend process. For native Windows PowerShell startup and connectivity checks, see [`docs/windows-backend.md`](docs/windows-backend.md).

1. Copy `.env.example` to `.env` and set `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and the server-only `SUPABASE_SERVICE_ROLE_KEY`.
2. Set `CORS_ORIGINS` to the exact local frontend origin. Set `OPENAI_API_KEY` only when hosted model features are required.
3. From the repository root, start both containers with `docker compose up --build`. Compose starts `ai-api` on port 8000 and a separate restartable `ai-worker`; the worker shares the backend image and environment. For native Windows development, run Uvicorn and `python -m app.worker` in separate PowerShell windows from `backend/`; the API process does not start a worker automatically.
4. Check `http://localhost:8000/health`. `/health` is a process health check and does not prove provider or database reachability. Check `/docs` for the API surface and inspect container logs plus job records for worker/provider errors.
5. Install the Tesseract system executable in the backend image/host if OCR is required. OpenAI speech uses `OPENAI_TTS_MODEL` (default `tts-1`) and `OPENAI_TTS_VOICE` (default `alloy`). Local speech fallback is provided by browser speech synthesis and requires no API key.

The queue depends on Supabase/Postgres and Storage availability. Run at least one worker replica; multiple replicas can safely claim separate jobs. Monitor queue age, failed counts, processing duration, storage usage, provider rate limits, and worker heartbeats. The default 20-minute lease and 4 attempts are code/database defaults, not an SLA. Large workloads need load testing and operational tuning.

## Configuration and security

- Frontend: set `VITE_AI_API_URL` to the HTTPS FastAPI base URL (defaults to `http://localhost:8000`). The existing Vercel rewrite serves the React Router SPA from `index.html`.
- Backend: `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_TTS_MODEL`, `OPENAI_TTS_VOICE`, `CORS_ORIGINS`, and `MAX_UPLOAD_BYTES` are read server-side. The service-role key and OpenAI key must never be included in Vite variables or frontend code.
- CORS should contain only deployed frontend origins, not `*`. The current default is localhost for development.
- Add deployment callback routes `/auth/callback` and `/reset-password` to the Supabase Auth redirect allow-list. The frontend constructs absolute callback URLs from the app's current origin; also configure the deployed origin in Supabase URL Configuration.
- Keep the Supabase `learning-materials` bucket private. Service-role access is restricted in API handlers by verified ownership or course enrollment before generating short-lived signed links. Do not expose storage paths or service keys to unauthenticated callers.
- FastAPI verifies bearer access tokens with Supabase Auth. User-scoped endpoints filter every record by the verified identity; teaching and admin endpoints check the stored `profiles.role`. Postgres RLS is enabled on application tables and policies restrict user/course records. Service-role code bypasses RLS, so its explicit owner/role checks remain essential.
- Configure HTTPS, rate limits, upload limits, secret rotation, backups/restore drills, dependency scanning, and centralized redacted logs in the hosting platform. No production deployment or external service has been verified from this workspace.

## Database changes and migration recovery

The connected Supabase project was inspected through catalog tools and retains its existing records and platform configuration. A recovered baseline and a separate policy repair are now version-controlled under `database/migrations/`, with inventory, order, clean-project setup, rollback limits, and verification caveats in `database/recovery/README.md`. These files are not in the externally managed `supabase/migrations/` directory and were not replayed against the populated connected project.

The live catalog showed 15 application tables with RLS enabled, 62 constraints, 31 indexes, 43 public plus 3 storage policies, two triggers, and four public application functions. The connected project's private `learning-materials` bucket and user-folder storage policies were also inspected. The course assignment/material read policies were found to contain a tautological enrollment comparison, and self-profile inserts could specify an elevated role. Those three RLS policy expressions were repaired in the connected project without changing/deleting rows; migration 002 captures the repair. Queue RPC execution is verified as service-role-only. See `docs/production-runbook.md` for rollout and recovery steps. The baseline is catalog-reconstructed but has not been applied to an isolated clean database, so DBA review/rehearsal remains a production gate.

## API and access control

All endpoints other than `/health` require `Authorization: Bearer <Supabase access token>`.

- `POST /documents/process`, `POST /study/generate`, `POST /tts`: enqueue durable jobs.
- `GET /jobs/{id}`, `POST /jobs/{id}/retry`: owner-only monitoring/retry.
- `GET /admin/jobs`, `POST /admin/jobs/{id}/retry`, `GET /admin/analytics`: administrator-only monitoring.
- `POST /chat`, `/images/analyze`, `/conversations`, and conversation message routes: private study interactions.
- `/courses`, `/courses/{id}/topics`, `/courses/{id}/materials`, `/courses/{id}/assignments`, `/courses/{id}/enrollments`, `/courses/{id}/submissions`, `/courses/{id}/analytics`: role- and enrollment-checked course workflows.
- `/assignments/mine`, `/assignments/{id}/submissions`, `/submissions/{id}/grade`: student submission and teacher grading workflows.
- `/analytics/summary`, `/analytics/quiz-attempt`, `/analytics/study-event`: persisted learner metrics and events.
- `/admin/users`, `/admin/users/{id}/role`: administrator user/role management.

See `backend/app/main.py` and `src/lib/aiApi.ts` for the complete request/response contract. Do not pass a caller-supplied user ID as proof of ownership.

## Analytics and research evaluation

Analytics are computed from stored quiz attempts, study events, course enrollments/progress, assignments, and submissions. Teacher course summaries report stored enrollment progress and graded assignment scores. Platform counts are database record counts, not user-engagement estimates. Topic mastery is not claimed as a validated psychometric measure; quiz averages are attempts, not a causal learning gain. The dashboard's weekly activity counts only stored events.

`backend/app/research/metrics.py` and `backend/app/research/benchmark.py` provide deterministic Recall@K, Precision@K, MRR, NDCG, citation precision, token-overlap answer-faithfulness proxy, OCR/transcription word error rate, adaptive score change, and processing-latency summaries. The synthetic fixtures include retrieval IDs and examples for OCR, speech, answers/citations, quiz-score changes, and latency. Run the benchmark modules from `backend/` with `python -m app.research.benchmark app/research/fixtures/retrieval_synthetic.jsonl` and `python -m app.research.evaluate_fixture app/research/fixtures/evaluation_synthetic.json`. These are reproducibility smoke fixtures only, not model evaluation results. No experimental results are claimed. Human-labeled retrieval/answer/OCR/speech datasets and representative latency traces still need to be collected and reviewed before publishing research conclusions.

## Testing

Use CPython 3.12 and install backend dependencies in an isolated environment from `backend/requirements.txt` (for example, `python -m pip install -r backend/requirements.txt`). Backend test command from the repository root: `python -m pytest -c backend/pytest.ini backend/tests`. Tests cover basic API health/auth/role checks and deterministic parser/text/research and job retry helpers. Optional live Supabase tests skip unless their documented credentials are configured. `test_security_live.py` requires two staging student tokens and fixture JSON environment variables so it can confirm the owner can read each seeded row before asserting the other student cannot; the role mutation test verifies the original account remains a student. Do not use production accounts for those tests. Worker restart/recovery, provider, OCR-binary, and complete course workflow tests still require staging infrastructure.

In this development environment no Python execution/test runner or live test Supabase credentials were available, so backend tests and live integrations have **not** been executed. Do not treat authored tests as passing. Frontend type/build checks are recorded only for the exact current snapshot in the completion report.

## Deployment readiness and remaining limitations

- Compose runs separate API and worker containers with restart policies and an API health check. Health currently indicates process liveness only; add a monitored database/provider readiness check appropriate to deployment.
- Configure `CORS_ORIGINS`, browser `VITE_AI_API_URL`, server-only secrets, Supabase redirect allow-list, private Storage bucket/policies, and the reviewed database schema before releasing.
- OpenAI chat, embeddings, vision, Whisper, and TTS are unverified until valid credentials and eligible models are configured. Without OpenAI, extractive study prompts and lexical retrieval are development fallbacks. OCR requires Tesseract. Local TTS uses browser support.
- Current file upload preview endpoint is not a substitute for the private Supabase storage workflow. Image description remains request-based; OCR/image document processing is queued.
- API integration and RLS code exists, but a staged full registration-to-submission workflow, password-reset email delivery, service-role isolation audit, external provider calls, and deployment have not been exercised in this environment. Configure staging credentials and run the test suite and user workflows before production.
- Monitoring currently emits structured request/worker logs and persists job status. External log aggregation, alerting, retention policy, abuse controls, and provider spend controls must be configured in the hosting platform.

## Relevant paths

- `src/pages/Index.tsx` — existing dashboard plus learner/teacher/admin interfaces.
- `src/lib/aiApi.ts` — typed browser API client.
- `backend/app/main.py` — authenticated FastAPI routes.
- `backend/app/services/jobs.py`, `backend/app/worker.py` — durable queue and worker.
- `backend/app/services/pipeline.py`, `generation.py`, `parsers.py`, `embeddings.py` — existing processing services and worker reuse.
- `backend/app/research/` — evaluation metrics, benchmark, and synthetic fixture.
- `backend/tests/` — backend test suite.
- `docker-compose.yml`, `backend/Dockerfile`, `.env.example` — local/deployment configuration examples.
- `vercel.json` — SPA rewrite for frontend deployment.
