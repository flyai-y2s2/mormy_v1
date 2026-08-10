"""Repository-root Vercel entrypoint for the cafe FastAPI application."""
import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).parent / "mormi-engine"
sys.path.insert(0, str(ENGINE_DIR))

from mormi_engine.api import app  # noqa: E402

__all__ = ["app"]
