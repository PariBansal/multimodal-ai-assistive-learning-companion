# LumenLearn

A calm, personal learning dashboard built with React, TypeScript, Vite, Tailwind, and Supabase. This project currently delivers account-based sign-in, private study-item storage, private file uploads, course progress tracking, study planning, and a companion interface that is explicit about its current AI limitations.

## Current functionality

- Email/password registration, sign-in, sign-out, and password-reset email flow through Supabase Auth.
- User profile creation on signup and row-level security for user-owned learning items.
- Persisted courses, notes, flashcard/quiz study items, and study sessions.
- Private file uploads for PDF, TXT, DOCX, images, and audio to the `learning-materials` bucket; 20 MB application-side limit.
- Responsive course library, progress tracking, study planner, accessible navigation, and a light/dark display toggle.
- Search over saved learning item titles and descriptions.

The document upload currently stores the original file and its library metadata. It does **not** extract document text, create embeddings, transcribe audio, run OCR, or answer questions with a language model. The companion clearly discloses that no AI provider is connected and does not fabricate citations. Course cards displayed before courses are added are illustrative dashboard suggestions, not saved or measured student records. The activity chart is decorative rather than persisted analytics.

## Stack and setup

The app is a Vite client application. Supabase is the backend for authentication, Postgres persistence, row-level security, and private object storage. The project has no Python/FastAPI backend, Docker Compose stack, or configured AI provider at this stage.

The Supabase project was configured with these resources:

- `public.profiles`: user profile, inserted by an auth signup trigger.
- `public.learning_items`: user-owned courses, notes, documents metadata, and study activity.
- Private `learning-materials` storage bucket, with user-folder policies.

The browser client uses the project URL and publishable key in `src/integrations/supabase/client.ts`. The publishable key is intended for browser use; access is constrained by Supabase RLS and storage policies. Never put a service-role key in frontend code.

For auth redirects, register the deployed app's `/auth/callback` and `/reset-password` URLs in Supabase Auth URL configuration. The app currently relies on the root session listener after email confirmation; a dedicated password-update route is not yet implemented, so password recovery is not end-to-end complete.

## Local development

Install dependencies using the package manager used by your environment, then start the Vite development server. Configure the Supabase Auth site URL and redirect allow-list for your preview/deployment origins. The database schema and storage policies are managed in the connected Supabase project (not as local migration files).

## Data model

`learning_items` uses a `kind` discriminator to keep simple personal study records in one user-owned table. Each record has title, description, progress, optional JSON metadata, and timestamps. RLS policies restrict select/insert/update/delete to rows where `user_id = auth.uid()`. `profiles` is keyed by `auth.users.id` and is readable/updatable only by the matching authenticated user. Private storage object names begin with the owning user UUID and storage policies enforce that ownership.

## Limitations and next steps

This is a functional initial release, not the full multimodal AI platform described in the broader vision. It does not yet include teacher/admin roles, shared courses/enrollments, document parsing and RAG, OCR, audio transcription, generated quizzes/flashcards, calendar scheduling, persisted notifications, or production analytics. These capabilities need backend processing and provider configuration; they are intentionally not represented as completed features. No benchmark results or model accuracy claims are made.
