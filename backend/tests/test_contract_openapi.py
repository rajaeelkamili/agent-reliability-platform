from __future__ import annotations

import json
from pathlib import Path

from app.main import app

SNAPSHOT = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"


def test_openapi_snapshot_exists() -> None:
    assert SNAPSHOT.exists(), (
        "docs/openapi.json is missing. Generate it with:\n"
        "    cd backend && python scripts/dump_openapi.py"
    )


def test_openapi_snapshot_matches_live_schema() -> None:
    expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    actual = json.loads(json.dumps(app.openapi()))

    assert actual == expected, (
        "The live OpenAPI schema drifted from docs/openapi.json.\n"
        "If the change is intentional, regenerate the snapshot with:\n"
        "    cd backend && python scripts/dump_openapi.py"
    )
