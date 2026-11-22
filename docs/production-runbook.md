# LumenLearn deployment and recovery runbook

This runbook supplements `README.md` and `database/recovery/README.md`. Provider calls, a deployment, and a staging full-workflow run have not been verified in this workspace. Do not label this release production-validated until the checklist below is complete.

## Services and deployment topology

- **Frontend:** build the existing Vite/React app with the organization's frontend provider (the checked-in `vercel.json` routes SPA paths to `index.html`). Configure `VITE_AI_API_URL` to the deployed HTTPS FastAPI base URL. Only the Supabase URL and publishable/anon key belong in browser configuration; both are public client credentials protected by RLS.
- **FastAPI API:** build from `backend/Dockerfile`, publish port 8000 behind HTTPS ingress, and provide backend secrets as platform secrets. The Docker image installs Tesseract and Python dependencies. Use a single API process or configured ASGI workers according to deployment capacity.
- **Background worker:** deploy the same backend image with command `python -m app.worker`. Keep at least one worker running; the SQL claim function uses row locking/leases so multiple workers may claim different jobs. Worker processes require server-only Supabase service-role access and the same optional OpenAI configuration as the API.
- **Local integration:** the checked-in `docker-compose.yml` runs `ai-api` and `ai-worker` separately. It expects a root `.env` file based on `.env.example`; do not commit a populated file.

## Environment reference

| Variable | Consumer | Required | Notes |
|---|---|---:|---|
| `SUPABASE_URL` | API, worker | yes | HTTPS project endpoint |
| `SUPABASE_ANON_KEY` | API | yes | Used only to validate caller access tokens via Supabase Auth |
| `SUPABASE_SERVICE_ROLE_KEY` | API, worker | yes | Secret; never set as `VITE_*`, never log, never ship to browsers |
| `OPENAI_API_KEY` | API, worker | optional for non-hosted fallbacks | Enables hosted text generation, embeddings, image descriptions, Whisper, and TTS; keep server-side |
| `OPENAI_MODEL` | API | optional | Defaults in `backend/app/config.py`; vision/chat capability depends on chosen model |
| `OPENAI_TTS_MODEL` | worker | optional | Defaults to `tts-1` |
| `OPENAI_TTS_VOICE` | worker | optional | Defaults to `alloy` |
| `CORS_ORIGINS` | API | yes for deployment | Comma-separated exact origins, e.g. `https://learn.example.org`; do not use `*` |
| `MAX_UPLOAD_BYTES` | API | optional | Defaults to 20 MiB; set within gateway and Storage limits too |
| `VITE_AI_API_URL` | frontend build | yes for deployed AI features | HTTPS FastAPI origin; a Vite variable is public, so never put secrets in it |

The Supabase publishable key is embedded in the existing frontend integration as a public key; its safety depends on RLS and limited grants. Rotate leaked service-role/OpenAI credentials immediately through the provider's secret manager; never put replacement values in this repository.

## Database rollout

1. For the existing connected project, **do not run the recovered bootstrap**. That project already has all 15 application tables. Only the RLS repairs listed in the recovery README were applied to it.
2. For a new project, provision Auth and Storage first, then have the approved migration system apply `database/migrations/20261122000100_lumenlearn_recovered_schema.sql` to an empty application schema and then `20261122000200_repair_rls_course_scope_and_roles.sql`. The files are a reviewed SQL bundle outside the externally managed `supabase/migrations` directory; the deployment system owner must integrate them through its managed workflow.
3. Verify table/constraint/index/policy counts and function execute grants against `database/recovery/README.md`; verify no app table has anon access, queue RPCs remain service-role-only, the bucket is private, and the Auth callback/reset URLs are allow-listed.
4. Never resolve schema drift by dropping tables or disabling RLS. Back up first, compare catalog definitions, and author a forward-only additive migration for approved drift.

## Secrets, Auth, and CORS

- Add the exact deployed `/auth/callback` and `/reset-password` origins/paths to Supabase Auth redirect allow-lists. Configure email confirmation and recovery templates to honor the requested redirect target. Confirm project Site URL separately; do not depend on it as a fallback.
- Configure FastAPI `CORS_ORIGINS` for the frontend domain only. The application now allows the needed `GET`, `POST`, `PATCH`, and `DELETE` methods and only `Authorization`/`Content-Type` request headers. Verify preflight requests from the exact deployed origin.
- The user access token is verified with Supabase Auth before protected FastAPI routes run. Never trust a `user_id` from request JSON. Role-gated routes query `profiles.role`; the authenticated user's profile cannot change its role, and self-insert is limited to student. Admin role changes use the server credential after an admin check.
- Supabase Auth handles browser session persistence/refresh. Validate sign-up confirmation, sign-in, sign-out, expiry/re-login, reset email, recovery callback, and password update in staging.

## Health, monitoring, and troubleshooting

- The Compose health check calls `GET /health`. This is a liveness/provider-mode indicator, **not** a database, bucket, OpenAI, or worker readiness test. Add a separate monitored synthetic check in hosting that exercises a safe Supabase read and worker/job heartbeat without exposing secrets.
- API and worker logs are structured JSON events. Route logs include path/status/duration; worker logs include job identifiers and attempts. Configure log retention, redaction, alerting, and aggregation in the host. Do not log bearer tokens, payload text, source documents, or secret values.
- Monitor oldest queued-job age, queued/processing/failed counts, attempts, worker heartbeats, API 4xx/5xx rates, DB/storage health, provider errors, upload rejection rates, and provider spend.
- **401s:** verify that callers send the Supabase access token (not the publishable key) and `SUPABASE_ANON_KEY` matches the project.
- **403s:** verify the profile role and course ownership/enrollment; do not grant service-role tokens to clients to work around authorization.
- **Jobs remain queued:** verify worker process status, Supabase connectivity, function execute grant to service role, and `claim_processing_job` configuration.
- **OCR failures:** ensure Tesseract is present in the final image and test representative scans; OCR is not enabled by merely setting an API key.
- **OpenAI failures:** verify model access, provider billing/rate limits, configured secret, and provider status. The health route does not probe OpenAI.
- **Browser CORS errors:** match the complete scheme/host/port against `CORS_ORIGINS`, then verify `PATCH` is allowed on deployments serving teacher/admin forms.
- **Storage failures:** verify private bucket ID and object path prefix equals the authenticated user UUID. Course-shared access is issued by FastAPI only after course enrollment/ownership validation and uses short-lived signed URLs.

## Rate limits and abuse controls

FastAPI currently has no built-in per-user or IP rate limiter. Before production, configure ingress/API-gateway limits for token-authenticated requests and stricter limits for `/chat`, `/images/analyze`, uploads, job creation, retries, signup, and password reset. Apply upload byte limits at ingress, FastAPI, and Storage; cap request body sizes and timeouts; monitor provider spend. Do not treat a per-process in-memory limiter as sufficient for multiple workers/replicas.

## Backup and recovery

- Enable an appropriate Supabase database backup/PITR plan and schedule separate Storage-object backups/retention. A database snapshot alone does not recover uploaded files.
- Before migration, record a named database restore point and verify recent object backup completeness. Rehearse restores into a separate project and validate Auth/profile references and Storage object paths.
- Keep secrets in a recoverable secret manager with access control, rotation, and documented recovery; do not place secret values in SQL dumps.
- Database restore is the rollback mechanism for destructive/corrupting failures. Do not use `DROP`, `TRUNCATE`, project reset, or table recreation on the populated project. The policy-only migration 002 changes no rows and its rollback should restore a reviewed safe policy, never the old tautological expression.

## Test and release gates

The backend tests are authored but have not been run in this environment. Install CPython 3.12, create an isolated environment, install the pinned dependencies from `backend/requirements.txt`, then execute the repository-root command documented in README: `python -m pytest -c backend/pytest.ini backend/tests`. Capture output and resolve failures against the implementation; do not label authored tests as passing.

Before release, use an isolated staging Supabase project and distinct student A/student B, teacher, and admin identities. The optional `backend/tests/test_security_live.py` consumes `AUDIT_STUDENT_A_TOKEN`, `AUDIT_STUDENT_B_TOKEN`, `AUDIT_STUDENT_A_ID`, `AUDIT_STUDENT_B_PRIVATE_ROWS`, and `AUDIT_STUDENT_B_COURSE_ROWS`, along with `SUPABASE_URL` and `SUPABASE_ANON_KEY`. Set the two row variables to JSON maps of table names to equality-filter columns, using rows that B can read but A cannot; include private `learning_items`, `documents`, `document_chunks`, `processing_jobs`, `conversations`, `messages`, plus an assignment and course-material row for a course B is enrolled in and A is not. It verifies B can first read each seed row, then verifies A receives no rows, and attempts a self-role update to confirm the profile stays student. These test tokens must belong only to disposable staging identities. Also verify storage object isolation, non-admin role changes, teacher ownership, admin route denial, and signed-link expiry; these remaining checks are not automated here. Then execute each learner, teacher, and admin workflow listed in the audit request and save test evidence. No end-to-end workflow was run here.
