import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .config import DATA_DIR, SUBMISSIONS_DIR

_write_lock = threading.Lock()


def load_data(name: str):
    with open(DATA_DIR / f"{name}.json", encoding="utf-8") as f:
        return json.load(f)


def load_submissions(kind: str) -> list[dict]:
    path = SUBMISSIONS_DIR / f"{kind}.json"
    if not path.exists():
        return []
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        return []
    return list(reversed(records))


def save_submission(kind: str, payload: dict) -> dict:
    record = {
        "id": uuid.uuid4().hex,
        "created_at": datetime.now(timezone.utc).isoformat(),
        **payload,
    }
    path: Path = SUBMISSIONS_DIR / f"{kind}.json"
    with _write_lock:
        SUBMISSIONS_DIR.mkdir(parents=True, exist_ok=True)
        records = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        records.append(record)
        path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    return record
