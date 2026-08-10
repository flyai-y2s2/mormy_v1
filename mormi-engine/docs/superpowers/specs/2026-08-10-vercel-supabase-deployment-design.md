# Mormi Cafe Vercel + Supabase Deployment Design

## Goal

Deploy the existing Mormi Cafe FastAPI application on Vercel so external users can complete cafe stages without losing session, progression, achievement, or teacher-report data when a serverless instance restarts.

## Approved Architecture

- Vercel serves the FastAPI API and the existing `/cafe` and `/teacher` web clients.
- Supabase PostgreSQL is the production source of truth for active cafe sessions and learner records.
- Local development keeps the current filesystem repository when `DATABASE_URL` is absent.
- Application code selects a repository from configuration; scenario and arithmetic logic do not depend on the storage implementation.
- Secrets are read only from environment variables and are never committed or printed.

## Storage Model

### `cafe_sessions`

- `session_id text primary key`
- `learner_id text not null`
- `state jsonb not null`
- `created_at timestamptz not null default now()`
- `updated_at timestamptz not null default now()`
- `expires_at timestamptz not null`

The API creates a row during `/cafe/start`, reads and updates it during every `/cafe/turn`, and no longer relies on process memory in production. Sessions expire after 24 hours.

### `learner_records`

- `learner_id text primary key`
- `record jsonb not null`
- `updated_at timestamptz not null default now()`

The JSON record preserves the existing contract: `helpTotal`, `byMonth`, `cleared`, `unlocked`, and the latest 50 teacher-visible session summaries.

## Runtime Flow

1. `/cafe/start` loads the learner record, creates scenario state, merges unlock progress, persists the active session, and returns the existing response shape.
2. `/cafe/turn` loads the session by ID, returns a clear expired-session response when absent, applies the deterministic scenario transition, persists the new state, and records achievements when a stage clears.
3. `/cafe/report/{learner_id}` keeps Bearer-token protection and reads the same learner record through the repository.
4. The frontend handles an expired session by returning to the name screen with a friendly restart message.

## Configuration

- `DATABASE_URL`: Supabase transaction-pooler PostgreSQL URL used by Vercel Functions.
- `ANTHROPIC_API_KEY`: runtime Mormi speech generation.
- `MORMI_TEACHER_TOKEN`: teacher report authorization.
- `MORMI_ALLOWED_ORIGINS`: production Vercel origin plus optional custom domain.
- `MORMI_MOCK=0`: prevents development mock labels in production.

`OPENAI_API_KEY` is not required by the deployed runtime unless asset generation is intentionally exposed later.

## Vercel Packaging

- Add a root ASGI entry point that imports `mormi_engine.api:app`.
- Add Vercel configuration and Python dependency metadata without changing local startup commands.
- Keep generated images and browser assets deployable with the application; confirm package size before production deployment.
- Add a health endpoint used for post-deployment verification.

## Database Bootstrap

The application includes an idempotent SQL migration file. The migration creates only the two tables and their update-time indexes. Schema application happens once against Supabase before production traffic. The application database role receives only the table permissions it needs.

## Error Handling

- Database connection or write failures return a temporary-service response and never silently claim progress was saved.
- Missing sessions return HTTP 404 with a stable `session_expired` code.
- Missing production secrets fail health/deployment checks without exposing secret values.
- Local filesystem failures retain the existing non-destructive behavior.

## Verification

- Repository contract tests run against an in-memory fake and preserve current record semantics.
- API tests prove sessions survive a simulated process-memory reset.
- Tests cover session expiry, stage unlock persistence, achievement de-duplication, and protected teacher reports.
- Existing cafe tests and evaluation harness remain passing.
- After deployment, verify `/health`, `/cafe`, one complete stage, page refresh/resume behavior, and teacher-report authorization on the production URL.

## Deployment Completion Criteria

- A public Vercel production URL opens the cafe app on mobile and desktop.
- Two consecutive API requests may reach different serverless instances without losing state.
- Progress remains after a fresh browser session for the same learner identifier.
- No secret is present in Git, browser JavaScript, logs, or chat.
- Production UI contains no `(목 발화)` development marker.
