# Mormi Cafe Vercel + Supabase Deployment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deploy Mormi Cafe to Vercel with durable Supabase-backed sessions, learner progress, achievements, and teacher reports.

**Architecture:** Introduce a small repository contract selected by environment. Local development uses the existing JSON-file behavior, while production uses PostgreSQL JSONB rows for active sessions and learner records; FastAPI remains the sole frontend/API server.

**Tech Stack:** Python 3.12, FastAPI, psycopg 3, PostgreSQL/Supabase, pytest, Vercel Python Functions

## Global Constraints

- Preserve current `/cafe/start`, `/cafe/turn`, `/cafe/report/{learner_id}`, `/cafe`, and `/teacher` behavior.
- Never print, commit, or return secret values.
- Use `DATABASE_URL` only on the server and prefer the Supabase transaction-pooler URL for Vercel.
- Active sessions expire after 24 hours.
- Learner records retain at most 50 session summaries.
- Arithmetic and scenario transitions remain deterministic Python code.
- Production must use `MORMI_MOCK=0` and must not display `(목 발화)`.

---

### Task 1: Durable Repository Contract

**Files:**
- Create: `mormi_engine/repository.py`
- Create: `tests/test_repository.py`
- Modify: `requirements.txt`

**Interfaces:**
- Produces: `Repository.load_record(learner_id)`, `save_record(learner_id, record)`, `create_session(session_id, learner_id, state)`, `load_session(session_id)`, and `save_session(session_id, state)`.
- Produces: `get_repository()` selecting PostgreSQL when `DATABASE_URL` is set and filesystem otherwise.

- [ ] **Step 1: Write failing repository contract tests**

```python
def test_memory_repository_round_trips_session():
    repo = MemoryRepository()
    repo.create_session("s1", "kid", {"phase": "map"})
    assert repo.load_session("s1") == {"phase": "map"}

def test_memory_repository_expires_session(monkeypatch):
    repo = MemoryRepository(now=lambda: datetime(2026, 8, 10, tzinfo=UTC))
    repo.create_session("s1", "kid", {"phase": "map"})
    repo.now = lambda: datetime(2026, 8, 12, tzinfo=UTC)
    assert repo.load_session("s1") is None
```

- [ ] **Step 2: Run `pytest tests/test_repository.py -v` and confirm import failures**
- [ ] **Step 3: Implement the repository protocol, local adapter, memory test adapter, PostgreSQL adapter, and 24-hour expiry**
- [ ] **Step 4: Add `psycopg[binary]>=3.2,<4` and run `pytest tests/test_repository.py -v`**
- [ ] **Step 5: Commit `feat: add durable cafe repositories`**

### Task 2: PostgreSQL Schema

**Files:**
- Create: `db/001_cafe_storage.sql`
- Test: `tests/test_repository.py`

**Interfaces:**
- Consumes: PostgreSQL table names `cafe_sessions` and `learner_records` from `PostgresRepository`.
- Produces: idempotent schema with JSONB payloads and expiry/update indexes.

- [ ] **Step 1: Add a failing schema-shape test that reads the SQL and asserts both tables, JSONB columns, primary keys, and `expires_at` exist**
- [ ] **Step 2: Run `pytest tests/test_repository.py::test_postgres_schema_matches_repository -v` and confirm failure**
- [ ] **Step 3: Add `CREATE TABLE IF NOT EXISTS` statements and indexes matching repository queries exactly**
- [ ] **Step 4: Run the repository tests and confirm they pass**
- [ ] **Step 5: Commit `feat: add cafe postgres schema`**

### Task 3: Persist FastAPI Cafe Sessions

**Files:**
- Modify: `mormi_engine/api.py`
- Modify: `mormi_engine/store.py`
- Create: `tests/test_cafe_persistence.py`

**Interfaces:**
- Consumes: `get_repository()` from Task 1.
- Produces: repository-backed start, turn, achievement, and teacher-report flows with unchanged successful response bodies.

- [ ] **Step 1: Write failing API tests that replace the repository with `MemoryRepository`, start a session, clear process memory, and successfully continue the same session**
- [ ] **Step 2: Add tests for HTTP 404 `{ "code": "session_expired" }`, persisted unlocks, achievement de-duplication, and token-protected teacher reports**
- [ ] **Step 3: Run `pytest tests/test_cafe_persistence.py -v` and confirm failures**
- [ ] **Step 4: Route learner-record helpers and active cafe sessions through the repository; remove production dependence on `CAFE_SESSIONS`**
- [ ] **Step 5: Run `pytest tests/test_cafe_persistence.py tests/test_cafe.py tests/test_cafe_security.py -v`**
- [ ] **Step 6: Commit `feat: persist cafe sessions and progress`**

### Task 4: Friendly Session Recovery and Production Health

**Files:**
- Modify: `cafe/index.html`
- Modify: `mormi_engine/api.py`
- Modify: `tests/test_cafe_persistence.py`

**Interfaces:**
- Produces: `GET /health` with non-secret readiness fields and frontend recovery for `session_expired`.

- [ ] **Step 1: Add failing tests for `/health` and the stable expired-session response**
- [ ] **Step 2: Run the targeted tests and confirm failure**
- [ ] **Step 3: Implement `/health` returning `{status, storage, llmConfigured, teacherAccessConfigured}` without values**
- [ ] **Step 4: Make the browser return to the name screen with a Korean restart message when a session expires**
- [ ] **Step 5: Run targeted API tests and a local browser playthrough**
- [ ] **Step 6: Commit `feat: add production readiness and session recovery`**

### Task 5: Vercel Packaging

**Files:**
- Create: `app.py`
- Create: `vercel.json`
- Modify: `.env.example`
- Modify: `.gitignore`
- Modify: `README.md`
- Test: `tests/test_deployment_config.py`

**Interfaces:**
- Produces: Vercel-detectable ASGI app and documented environment-variable contract.

- [ ] **Step 1: Write failing deployment tests asserting `app.py` exports the FastAPI app, Vercel routes preserve `/cafe/assets`, and example env files contain names only**
- [ ] **Step 2: Run `pytest tests/test_deployment_config.py -v` and confirm failure**
- [ ] **Step 3: Add the ASGI entry point, minimal Vercel configuration, safe env template, and deployment instructions**
- [ ] **Step 4: Run deployment tests and inspect the packaged asset size**
- [ ] **Step 5: Run the entire pytest suite and cafe evaluation harness**
- [ ] **Step 6: Commit `build: prepare cafe app for Vercel`**

### Task 6: Provision and Deploy

**Files:**
- Modify only through Vercel/Supabase environment configuration; never write secret values to repository files.

**Interfaces:**
- Consumes: `DATABASE_URL`, `ANTHROPIC_API_KEY`, `MORMI_TEACHER_TOKEN`, `MORMI_ALLOWED_ORIGINS`, and `MORMI_MOCK`.
- Produces: public production URL and initialized production database.

- [ ] **Step 1: Connect the repository to a Vercel project and create or attach PostgreSQL through the approved integration path**
- [ ] **Step 2: Apply `db/001_cafe_storage.sql` using a secret-safe database command**
- [ ] **Step 3: Copy required environment variables into Vercel Production and Preview scopes without printing values**
- [ ] **Step 4: Deploy a preview, inspect build/runtime logs, and call `/health`**
- [ ] **Step 5: Complete one cafe stage in the preview, refresh, resume, and verify the protected teacher report**
- [ ] **Step 6: Promote the verified deployment to production and record the public URL**

### Task 7: Final Verification

**Files:**
- Create: `docs/reports/2026-08-10-vercel-production-verification.md`

**Interfaces:**
- Produces: evidence for tests, evaluation, production health, mobile browser behavior, persistence, and secret-safety checks.

- [ ] **Step 1: Run `pytest -q` and save the exact result count**
- [ ] **Step 2: Run `python evals/eval_run.py` and record the report path**
- [ ] **Step 3: Verify the production flow at a mobile viewport and check browser console/network errors**
- [ ] **Step 4: Search tracked files for secret assignment patterns and confirm no values were committed**
- [ ] **Step 5: Write the verification report with the production URL and remaining operational notes**
- [ ] **Step 6: Commit `docs: record Vercel production verification`**
