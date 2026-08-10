from datetime import UTC, datetime, timedelta
from pathlib import Path
import tempfile

from mormi_engine.repository import FileRepository, MemoryRepository, get_repository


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


def test_vercel_repository_uses_temp_directory(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("MORMI_DATA_DIR", raising=False)
    monkeypatch.setenv("VERCEL", "1")

    repo = get_repository()

    assert repo.data_dir == Path(tempfile.gettempdir()) / "mormi-cafe"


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
