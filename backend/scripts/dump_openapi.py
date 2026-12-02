"""Write the committed OpenAPI snapshot used by the contract test.

Run from the backend directory after changing any route, schema, or error handler:

    python scripts/dump_openapi.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402

SNAPSHOT = BACKEND_DIR.parent / "docs" / "openapi.json"


def main() -> None:
    schema = app.openapi()
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT.write_text(
        json.dumps(schema, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {SNAPSHOT} ({len(schema.get('paths', {}))} paths)")


if __name__ == "__main__":
    main()
