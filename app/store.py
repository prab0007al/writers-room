"""MongoDB persistence. The connection is lazy, so importing this never fails."""

import os
import time
import uuid
from functools import lru_cache
from typing import Any

from pymongo import ASCENDING, DESCENDING, MongoClient


@lru_cache(maxsize=1)
def db() -> Any:
    uri = os.environ.get("MONGODB_URI", "")
    if not uri:
        raise RuntimeError("MONGODB_URI is not set")
    if uri == "mongomock":
        import mongomock

        client = mongomock.MongoClient()
    else:
        client = MongoClient(uri, serverSelectionTimeoutMS=8000)
    return client[os.environ.get("MONGODB_DB", "writers_room")]


def _out(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    if doc is None:
        return None
    result = dict(doc)
    result["id"] = result.pop("_id")
    return result


def ensure_indexes() -> None:
    db().episodes.create_index(
        [("series_id", ASCENDING), ("number", ASCENDING), ("attempt", ASCENDING)]
    )
    db().agent_calls.create_index("run_id")
    db().series.create_index([("created_at", DESCENDING)])


def create_series(synopsis: str, language: str) -> dict[str, Any]:
    doc = {
        "_id": uuid.uuid4().hex[:8],
        "synopsis": synopsis,
        "language": language,
        "bible": None,
        "created_at": time.time(),
    }
    db().series.insert_one(doc)
    result = _out(doc)
    if result is None:
        raise RuntimeError("Failed to create series")
    return result


def get_series(sid: str) -> dict[str, Any] | None:
    return _out(db().series.find_one({"_id": sid}))


def list_series(limit: int = 50) -> list[dict[str, Any]]:
    return [
        result
        for doc in db().series.find().sort("created_at", -1).limit(limit)
        if (result := _out(doc)) is not None
    ]


def save_bible(sid: str, bible: dict[str, Any]) -> None:
    db().series.update_one({"_id": sid}, {"$set": {"bible": bible}})


def create_episode(
    sid: str, number: int, attempt: int = 1, note: str = ""
) -> dict[str, Any]:
    now = time.time()
    doc = {
        "_id": f"{sid}-{number}-{attempt}",
        "series_id": sid,
        "number": number,
        "attempt": attempt,
        "note": note,
        "status": "queued",
        "stage": "queued",
        "error": None,
        "created_at": now,
        "updated_at": now,
    }
    db().episodes.insert_one(doc)
    result = _out(doc)
    if result is None:
        raise RuntimeError("Failed to create episode")
    return result


def get_episode(eid: str) -> dict[str, Any] | None:
    return _out(db().episodes.find_one({"_id": eid}))


def update_episode(eid: str, **fields: Any) -> None:
    fields["updated_at"] = time.time()
    db().episodes.update_one({"_id": eid}, {"$set": fields})


def transition(
    eid: str, from_status: str, to_status: str, **fields: Any
) -> bool:
    """Atomically change status; return False unless the episode has from_status."""
    fields.update(status=to_status, updated_at=time.time())
    result = db().episodes.update_one(
        {"_id": eid, "status": from_status}, {"$set": fields}
    )
    return result.matched_count == 1


def list_episodes(sid: str) -> list[dict[str, Any]]:
    cursor = (
        db()
        .episodes.find({"series_id": sid}, {"rounds": 0, "final_script": 0})
        .sort([("number", 1), ("attempt", 1)])
    )
    return [
        result
        for doc in cursor
        if (result := _out(doc)) is not None
    ]


def latest_episode(sid: str) -> dict[str, Any] | None:
    return _out(
        db().episodes.find_one(
            {"series_id": sid}, sort=[("number", -1), ("attempt", -1)]
        )
    )


def approved_episodes(sid: str, before: int) -> list[dict[str, Any]]:
    cursor = (
        db()
        .episodes.find(
            {"series_id": sid, "status": "approved", "number": {"$lt": before}}
        )
        .sort("number", 1)
    )
    return [
        result
        for doc in cursor
        if (result := _out(doc)) is not None
    ]


def recover_stale_jobs() -> int:
    """Mark queued or running jobs as failed after a single-process restart."""
    result = db().episodes.update_many(
        {"status": {"$in": ["queued", "running"]}},
        {
            "$set": {
                "status": "failed",
                "stage": "failed",
                "error": "Server restarted during generation. Retry.",
            }
        },
    )
    return result.modified_count


def count_episodes_since(ts: float) -> int:
    return db().episodes.count_documents({"created_at": {"$gte": ts}})


def log_call(row: dict[str, Any]) -> None:
    db().agent_calls.insert_one(dict(row))


def reset_for_tests() -> None:
    for collection in (db().series, db().episodes, db().agent_calls):
        collection.delete_many({})
