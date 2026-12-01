"""Bounded local diagnostic records; no upload service or match payload logging."""

import json
import threading
import urllib.parse
from datetime import UTC, datetime
from pathlib import Path

_lock = threading.Lock()
_LIMIT = 1024 * 1024


def append_event(root, event):
    result = {"at": datetime.now(UTC).isoformat()}
    for key, limit in {
        "session": 80,
        "kind": 80,
        "page": 300,
        "view": 100,
        "message": 2000,
        "stack": 8000,
        "asset": 500,
    }.items():
        value = event.get(key, "")
        if isinstance(value, str):
            if key in ("page", "asset"):
                value = (
                    urllib.parse.urlsplit(value).path
                    if not value.startswith(("blob:", "data:"))
                    else value.split(":", 1)[0] + ":"
                )
            result[key] = value[:limit]
    for key in ("line", "column"):
        value = event.get(key)
        if type(value) is int and 0 <= value <= 10000000:
            result[key] = value
    folder = Path(root) / "logs"
    line = json.dumps(result, ensure_ascii=True) + "\n"
    with _lock:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "frontend.jsonl"
        if path.exists() and path.stat().st_size + len(line.encode()) > _LIMIT:
            oldest = folder / "frontend.2.jsonl"
            oldest.unlink(missing_ok=True)
            previous = folder / "frontend.1.jsonl"
            if previous.exists():
                previous.replace(oldest)
            path.replace(previous)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(line)
    return result
