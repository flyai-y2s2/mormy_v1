from datetime import UTC, datetime, timedelta
from pathlib import Path

from mormi_engine.repository import FileRepository, MemoryRepository


def test_memory_repository_round_trips_session():
    now = datetime(2026, 8, 10, 9, 0, tzinfo=UTC)
    repo = MemoryRepository(now=lambda: now)

    repo.create_session("s1", "kid", {"phase": "map"})

    assert repo.load_session("s1") == {"phase": "map"}


def test_memory_repository_expires_session_after_24_hours():
    clock = {"now": datetime(2026, 8, 10, 9, 0, tzinfo=UTC)}
    repo = MemoryRepository(now=lambda: clock["now"])
    repo.create_session("s1", "kid", {"phase": "map"})

    clock["now"] += timedelta(hours=24, seconds=1)

    assert repo.load_session("s1") is None


def test_file_repository_round_trips_record_and_session(tmp_path: Path):
    repo = FileRepository(tmp_path)
    record = {"learnerId": "kid", "helpTotal": 2, "sessions": []}

    repo.save_record("kid", record)
    repo.create_session("s1", "kid", {"phase": "map"})
    repo.save_session("s1", {"phase": "task"})

    assert repo.load_record("kid") == record
    assert repo.load_session("s1") == {"phase": "task"}


def test_postgres_schema_matches_repository():
    sql = (Path(__file__).parents[1] / "db" / "001_cafe_storage.sql").read_text("utf-8")
    normalized = " ".join(sql.lower().split())

    assert "create table if not exists cafe_sessions" in normalized
    assert "session_id text primary key" in normalized
    assert "state jsonb not null" in normalized
    assert "expires_at timestamptz not null" in normalized
    assert "create table if not exists learner_records" in normalized
    assert "learner_id text primary key" in normalized
    assert "record jsonb not null" in normalized
