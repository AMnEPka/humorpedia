"""Registry of published service pages backed by bundled HTML."""

import json
from pathlib import Path


_DATA_FILE = Path(__file__).resolve().parents[1] / "data" / "public_static_pages.json"


def read_static_pages() -> dict[str, dict[str, str]]:
    return json.loads(_DATA_FILE.read_text(encoding="utf-8"))


STATIC_CONTENT_PATHS = tuple(read_static_pages())
