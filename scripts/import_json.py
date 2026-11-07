"""One-off: load Day 2 JSON series into MongoDB. Marked legacy so Day 5 stats can exclude them."""
import json
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()
from app import store

store.ensure_indexes()
for f in sorted(Path("data/series").glob("*.json")):
    s = json.loads(f.read_text(encoding="utf-8"))
    if store.get_series(s["id"]):
        print("skip", s["id"]); continue
    ts = f.stat().st_mtime
    store.db().series.insert_one({"_id": s["id"], "synopsis": s["synopsis"], "language": s["language"],
                                  "bible": s["bible"], "created_at": ts, "legacy": True})
    for ep in s["episodes"]:
        store.db().episodes.insert_one({
            **ep, "_id": f"{s['id']}-{ep['number']}-1", "series_id": s["id"], "attempt": 1, "note": "",
            "status": "approved", "stage": "done", "error": None, "legacy": True,
            "final_round": ep.get("final_round", len(ep["rounds"]) - 1), "created_at": ts, "updated_at": ts})
    print("imported", s["id"], len(s["episodes"]), "episodes")