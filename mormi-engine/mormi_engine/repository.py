"""Persistence adapters for cafe learner records and active sessions."""
from __future__ import annotations

import json
import os
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Callable, Protocol

SESSION_TTL = timedelta(hours=24)


def empty_record(learner_id: str) -> dict:
    return {"learnerId": learner_id, "helpTotal": 0, "byMonth": {},
            "cleared": [], "unlocked": [], "sessions": []}


def _safe_id(value: str, fallback: str) -> str:
    return "".join(c for c in (value or fallback) if c.isalnum() or c in "-_")[:64] or fallback


class Repository(Protocol):
    def load_record(self, learner_id: str) -> dict: ...
    def save_record(self, learner_id: str, record: dict) -> None: ...
    def create_session(self, session_id: str, learner_id: str, state: dict) -> None: ...
    def load_session(self, session_id: str) -> dict | None: ...
    def save_session(self, session_id: str, state: dict) -> None: ...


class MemoryRepository:
    def __init__(self, now: Callable[[], datetime] | None = None):
        self.now = now or (lambda: datetime.now(UTC))
        self.records: dict[str, dict] = {}
        self.sessions: dict[str, dict] = {}

    def load_record(self, learner_id: str) -> dict:
        return json.loads(json.dumps(self.records.get(learner_id, empty_record(learner_id))))

    def save_record(self, learner_id: str, record: dict) -> None:
        self.records[learner_id] = json.loads(json.dumps(record))

    def create_session(self, session_id: str, learner_id: str, state: dict) -> None:
        self.sessions[session_id] = {"learner_id": learner_id,
                                     "state": json.loads(json.dumps(state)),
                                     "expires_at": self.now() + SESSION_TTL}

    def load_session(self, session_id: str) -> dict | None:
        row = self.sessions.get(session_id)
        if not row or row["expires_at"] <= self.now():
            self.sessions.pop(session_id, None)
            return None
        return json.loads(json.dumps(row["state"]))

    def save_session(self, session_id: str, state: dict) -> None:
        row = self.sessions.get(session_id)
        if not row:
            raise KeyError(session_id)
        row["state"] = json.loads(json.dumps(state))
        row["expires_at"] = self.now() + SESSION_TTL


class FileRepository:
    def __init__(self, data_dir: Path | str):
        self.data_dir = Path(data_dir)
        self.record_dir = self.data_dir / "learners"
        self.session_dir = self.data_dir / "sessions"

    @staticmethod
    def _read(path: Path, default):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return default

    @staticmethod
    def _write(path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
            os.replace(temporary, path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    def load_record(self, learner_id: str) -> dict:
        return self._read(self.record_dir / f"{_safe_id(learner_id, 'guest')}.json",
                          empty_record(learner_id))

    def save_record(self, learner_id: str, record: dict) -> None:
        self._write(self.record_dir / f"{_safe_id(learner_id, 'guest')}.json", record)

    def create_session(self, session_id: str, learner_id: str, state: dict) -> None:
        self._write(self.session_dir / f"{_safe_id(session_id, 'session')}.json", {
            "learnerId": learner_id, "state": state,
            "expiresAt": (datetime.now(UTC) + SESSION_TTL).isoformat()})

    def load_session(self, session_id: str) -> dict | None:
        path = self.session_dir / f"{_safe_id(session_id, 'session')}.json"
        row = self._read(path, None)
        if not row:
            return None
        try:
            expires_at = datetime.fromisoformat(row["expiresAt"])
        except (KeyError, TypeError, ValueError):
            return None
        if expires_at <= datetime.now(UTC):
            path.unlink(missing_ok=True)
            return None
        return row.get("state")

    def save_session(self, session_id: str, state: dict) -> None:
        path = self.session_dir / f"{_safe_id(session_id, 'session')}.json"
        row = self._read(path, None)
        if not row:
            raise KeyError(session_id)
        row.update({"state": state, "expiresAt": (datetime.now(UTC) + SESSION_TTL).isoformat()})
        self._write(path, row)


class PostgresRepository:
    def __init__(self, database_url: str):
        self.database_url = database_url

    def _connect(self):
        import psycopg
        return psycopg.connect(self.database_url)

    def load_record(self, learner_id: str) -> dict:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT record FROM learner_records WHERE learner_id = %s", (learner_id,))
            row = cursor.fetchone()
        return row[0] if row else empty_record(learner_id)

    def save_record(self, learner_id: str, record: dict) -> None:
        from psycopg.types.json import Jsonb
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""INSERT INTO learner_records (learner_id, record) VALUES (%s, %s)
                ON CONFLICT (learner_id) DO UPDATE SET record=EXCLUDED.record, updated_at=now()""",
                           (learner_id, Jsonb(record)))

    def create_session(self, session_id: str, learner_id: str, state: dict) -> None:
        from psycopg.types.json import Jsonb
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""INSERT INTO cafe_sessions (session_id, learner_id, state, expires_at)
                VALUES (%s, %s, %s, now() + interval '24 hours')""",
                           (session_id, learner_id, Jsonb(state)))

    def load_session(self, session_id: str) -> dict | None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT state FROM cafe_sessions WHERE session_id=%s AND expires_at>now()",
                           (session_id,))
            row = cursor.fetchone()
        return row[0] if row else None

    def save_session(self, session_id: str, state: dict) -> None:
        from psycopg.types.json import Jsonb
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""UPDATE cafe_sessions SET state=%s, updated_at=now(),
                expires_at=now() + interval '24 hours' WHERE session_id=%s""",
                           (Jsonb(state), session_id))
            if cursor.rowcount != 1:
                raise KeyError(session_id)


def get_repository() -> Repository:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url:
        return PostgresRepository(database_url)
    default_root = (Path(tempfile.gettempdir()) / "mormi-cafe"
                    if os.getenv("VERCEL") else Path(__file__).parent.parent / "data")
    data_root = Path(os.getenv("MORMI_DATA_DIR", default_root))
    if data_root.name == "learners":
        data_root = data_root.parent
    return FileRepository(data_root)
