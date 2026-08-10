CREATE TABLE IF NOT EXISTS cafe_sessions (
    session_id TEXT PRIMARY KEY,
    learner_id TEXT NOT NULL,
    state JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS cafe_sessions_learner_idx ON cafe_sessions (learner_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS cafe_sessions_expiry_idx ON cafe_sessions (expires_at);

CREATE TABLE IF NOT EXISTS learner_records (
    learner_id TEXT PRIMARY KEY,
    record JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
