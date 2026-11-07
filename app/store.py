import json
import re
from pathlib import Path
from typing import Any

DIR = Path("data/series")
_SERIES_ID = re.compile(r"[A-Za-z0-9_-]+\Z")


def _series_path(series_id: str) -> Path:
    if not _SERIES_ID.fullmatch(series_id):
        raise ValueError("series_id may contain only letters, numbers, '_' and '-'")
    return DIR / f"{series_id}.json"


def save(series: dict[str, Any]) -> None:
    series_id = series.get("id")
    if not isinstance(series_id, str):
        raise ValueError("series must contain a string 'id'")
    DIR.mkdir(parents=True, exist_ok=True)
    _series_path(series_id).write_text(
        json.dumps(series, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load(series_id: str) -> dict[str, Any]:
    return json.loads(_series_path(series_id).read_text(encoding="utf-8"))
