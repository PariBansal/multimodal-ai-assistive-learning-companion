# Start the LumenLearn FastAPI backend on Windows

The frontend's current Vite port is `8080` (`vite.config.ts`). The AI API defaults to `http://localhost:8000`, but the request log showed browser calls failing at that address and there were no FastAPI server-error logs. This is consistent with the backend not being reachable from the browser; the repository has no process manager that starts Python alongside Dyad's Vite preview. It can also be a CORS failure, so the backend now allows the local Vite ports by default.

## One-time setup

Open Windows PowerShell at the repository root. The commands below use CPython 3.12 and the pinned requirements without changing the app build:

```powershell
Set-Location C:\path\to\LumenLearn\backend
py -3.12 --version
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\requirements.txt
Copy-Item .\.env.example .\.env
notepad .\.env
```

In `backend/.env`, enter the required Supabase project URL, anon key, and server-only service-role key from your local secret source. `OPENAI_API_KEY` is optional for a connectivity check; without it the API can return its explicit retrieval-only mode but will not generate an OpenAI answer. Never commit the populated `.env` file or put the service-role/OpenAI key in Vite variables. The repository `.gitignore` excludes local `.env` files.

`CORS_ORIGINS` in the template includes `http://localhost:8080`, `http://127.0.0.1:8080`, and the common Vite `5173` alternatives. If Dyad exposes the preview under a different exact origin, add that origin to `CORS_ORIGINS` (comma-separated; do not use `*`). If using the root Compose `.env`, update its `CORS_ORIGINS` too. Restart FastAPI after changing the environment.

## Start and check the API

Keep one PowerShell window open for the API; FastAPI runs in the foreground:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open a second PowerShell window at `backend/` and start the separate persistent queue worker. Running FastAPI alone does not execute queued document jobs:

```powershell
.\.venv\Scripts\python.exe -m app.worker
```

Keep both windows open. The worker polls Supabase every two seconds, claims queued jobs atomically, retries transient failures, and emits job outcomes to its console. Existing queued jobs will be picked up when it starts. In Docker Compose, `docker compose up --build` starts both `ai-api` and `ai-worker` automatically.

In a third PowerShell window, check liveness and the browser preflight:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
$origin = 'http://localhost:8080'
Invoke-WebRequest -Uri 'http://localhost:8000/chat' -Method Options -Headers @{
  Origin = $origin
  'Access-Control-Request-Method' = 'POST'
  'Access-Control-Request-Headers' = 'authorization,content-type'
}
```

`/health` is unauthenticated liveness and reports provider/embedding mode; it does not prove Supabase connectivity, document access, or OpenAI availability. The preflight response should include `Access-Control-Allow-Origin` equal to the requested local origin and permit POST/Authorization/Content-Type.

For authenticated chat, provide a current Supabase access token from a staging session and use an owner document ID that is processed and has chunks:

```powershell
$accessToken = Read-Host 'Paste a staging Supabase access token'
$headers = @{ Authorization = "Bearer $accessToken" }
$payload = @{ question = 'Summarize the main idea'; document_ids = @('YOUR_OWN_PROCESSED_DOCUMENT_UUID') } | ConvertTo-Json
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/chat' -Method Post -Headers $headers -ContentType 'application/json' -Body $payload
```

The response contract is `{ conversation_id, answer, citations, mode }`. A citation is returned only when a positive-scoring matching chunk is retrieved from a document owned by the authenticated user. If no source matches, the backend returns an explicit no-source response with an empty citation list. Without `OPENAI_API_KEY`, a retrieved passage is disclosed as retrieval-only development output—not an invented AI answer. With a configured key but provider failure, the response explicitly says the answer was not generated.

## Frontend connection

The typed frontend client in `src/lib/aiApi.ts` posts `/chat` with the bearer token and JSON `{ question, document_ids, conversation_id? }`; this matches FastAPI's `ChatRequest` and response fields. `VITE_AI_API_URL` overrides the base URL; otherwise it defaults to `http://localhost:8000`, which is the correct browser-reachable address when FastAPI is running on the same Windows host. Set the Vite variable to a different reachable HTTP(S) URL if backend is elsewhere, then restart the Vite dev process so the build-time variable is reloaded. The frontend now reports the configured backend URL and CORS/startup checks when `fetch` cannot connect; it does not substitute an answer.

## Stop and troubleshoot

Stop FastAPI with Ctrl+C in its server window. If `py -3.12 --version` fails, install the official CPython 3.12 Windows x64 distribution and enable the Python launcher, then repeat setup. If the health request fails, inspect the server window for import/configuration errors and verify port 8000 is available. If health works but the browser still fails, compare the preview's exact browser origin with `CORS_ORIGINS`, verify the preflight response, check any local firewall rule, and confirm the frontend's `VITE_AI_API_URL`. A 401 from `/chat` means the API is reachable but the bearer token/Supabase Auth configuration is invalid; a 404/empty citations can mean the selected document is not owned/processed or has no matching chunks.

No backend launch, health request, preflight, authenticated chat, retrieval, citation, or provider test was executed by this workspace; these are local validation steps, not claimed results.
