import importlib.util
import json
from pathlib import Path

from fastapi import FastAPI

ROOT = Path(__file__).parents[1]


def test_vercel_entrypoint_exports_fastapi_app():
    spec = importlib.util.spec_from_file_location("vercel_app", ROOT / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert isinstance(module.app, FastAPI)


def test_vercel_bundle_includes_cafe_and_content_assets():
    config = json.loads((ROOT / "vercel.json").read_text("utf-8"))
    function = config["functions"]["app.py"]

    assert "cafe/**" in function["includeFiles"]
    assert "content/**" in function["includeFiles"]


def test_example_environment_contains_names_without_secrets():
    source = (ROOT / ".env.example").read_text("utf-8")
    values = {}
    for line in source.splitlines():
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value

    assert {"DATABASE_URL", "ANTHROPIC_API_KEY", "MORMI_TEACHER_TOKEN",
            "MORMI_ALLOWED_ORIGINS", "MORMI_MOCK"} <= values.keys()
    assert values["DATABASE_URL"] == ""
    assert values["ANTHROPIC_API_KEY"] == ""
    assert values["MORMI_TEACHER_TOKEN"] == ""
    assert values["MORMI_MOCK"] == "0"
