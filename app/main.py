import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from . import store
from .jobs import generate
from .review_links import verify as verify_review_link

load_dotenv()

ADMIN_KEY = os.environ.get("ADMIN_KEY", "")
DAILY_CAP = int(os.environ.get("MAX_EPISODES_PER_DAY", "10"))
APP_DIR = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(_app: FastAPI):
    store.ensure_indexes()
    recovered = store.recover_stale_jobs()
    if recovered:
        print(f"[startup] marked {recovered} interrupted job(s) as failed")
    yield


app = FastAPI(title="AI Writers' Room", lifespan=lifespan)
app.mount(
    "/static", StaticFiles(directory=APP_DIR / "static"), name="static"
)
templates = Jinja2Templates(directory=APP_DIR / "templates")


def require_key(x_admin_key: str = Header(default="")) -> None:
    if not ADMIN_KEY or not secrets.compare_digest(x_admin_key, ADMIN_KEY):
        raise HTTPException(status_code=401, detail="Missing or wrong admin key")


def _ep(eid: str) -> dict[str, Any]:
    episode = store.get_episode(eid)
    if episode is None:
        raise HTTPException(status_code=404, detail="Episode not found")
    return episode


def _cap() -> None:
    if store.count_episodes_since(time.time() - 86400) >= DAILY_CAP:
        raise HTTPException(
            status_code=429,
            detail="Daily generation limit reached (protects the free LLM quota)",
        )


class NewSeries(BaseModel):
    synopsis: str = Field(min_length=20, max_length=800)
    language: Literal["hinglish", "hindi", "english"] = "hinglish"


class Reject(BaseModel):
    note: str = Field(min_length=3, max_length=500)


class ReviewLinkAction(BaseModel):
    note: str | None = Field(default=None, min_length=3, max_length=500)


def _verify_review_signature(
    eid: str, action: str, expires: int, signature: str
) -> None:
    try:
        verify_review_link(eid, action, expires, signature)
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        status_code = 410 if str(error) == "Review link expired" else 403
        raise HTTPException(status_code=status_code, detail=str(error)) from error


@app.get("/api/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/api/series")
def list_series() -> list[dict[str, Any]]:
    return store.list_series()


@app.get("/api/series/{sid}")
def get_series(sid: str) -> dict[str, Any]:
    series = store.get_series(sid)
    if series is None:
        raise HTTPException(status_code=404, detail="Series not found")
    return {**series, "episodes": store.list_episodes(sid)}


@app.get("/api/episodes/{eid}")
def get_episode(eid: str) -> dict[str, Any]:
    episode = _ep(eid)
    series = store.get_series(episode["series_id"]) or {}
    return {
        **episode,
        "series_title": (series.get("bible") or {}).get("title"),
    }


@app.post(
    "/api/series",
    status_code=202,
    dependencies=[Depends(require_key)],
)
def create_series(body: NewSeries, bg: BackgroundTasks) -> dict[str, str]:
    _cap()
    series = store.create_series(body.synopsis, body.language)
    episode = store.create_episode(series["id"], 1)
    bg.add_task(generate, series["id"], episode["id"])
    return {"series_id": series["id"], "episode_id": episode["id"]}


@app.post(
    "/api/series/{sid}/episodes",
    status_code=202,
    dependencies=[Depends(require_key)],
)
def next_episode(sid: str, bg: BackgroundTasks) -> dict[str, str]:
    if store.get_series(sid) is None:
        raise HTTPException(status_code=404, detail="Series not found")
    latest = store.latest_episode(sid)
    if latest is None or latest["status"] != "approved":
        raise HTTPException(
            status_code=409,
            detail="Approve (or retry) the latest episode before generating the next one",
        )
    _cap()
    episode = store.create_episode(sid, latest["number"] + 1)
    bg.add_task(generate, sid, episode["id"])
    return {"episode_id": episode["id"]}


@app.post(
    "/api/episodes/{eid}/approve",
    dependencies=[Depends(require_key)],
)
def approve(eid: str) -> dict[str, str]:
    _ep(eid)
    if not store.transition(eid, "review", "approved"):
        raise HTTPException(
            status_code=409, detail="Episode is not awaiting review"
        )
    return {"status": "approved"}


@app.post(
    "/api/episodes/{eid}/reject",
    status_code=202,
    dependencies=[Depends(require_key)],
)
def reject(
    eid: str, body: Reject, bg: BackgroundTasks
) -> dict[str, str]:
    episode = _ep(eid)
    _cap()
    if not store.transition(
        eid, "review", "rejected", reviewer_note=body.note
    ):
        raise HTTPException(
            status_code=409, detail="Episode is not awaiting review"
        )
    new_episode = store.create_episode(
        episode["series_id"],
        episode["number"],
        episode["attempt"] + 1,
        body.note,
    )
    bg.add_task(generate, episode["series_id"], new_episode["id"])
    return {"episode_id": new_episode["id"]}


@app.post(
    "/api/episodes/{eid}/retry",
    status_code=202,
    dependencies=[Depends(require_key)],
)
def retry(eid: str, bg: BackgroundTasks) -> dict[str, str]:
    episode = _ep(eid)
    if episode["status"] != "failed":
        raise HTTPException(
            status_code=409, detail="Only failed episodes can be retried"
        )
    _cap()
    new_episode = store.create_episode(
        episode["series_id"],
        episode["number"],
        episode["attempt"] + 1,
        episode.get("note", ""),
    )
    bg.add_task(generate, episode["series_id"], new_episode["id"])
    return {"episode_id": new_episode["id"]}


@app.get("/review/{eid}")
def review_link_page(
    request: Request,
    eid: str,
    action: Literal["approve", "reject"],
    expires: int,
    signature: str,
):
    _verify_review_signature(eid, action, expires, signature)
    episode = _ep(eid)
    if episode["status"] != "review":
        return templates.TemplateResponse(
            request,
            "review_action.html",
            {"episode": episode, "action": action, "expires": expires,
             "signature": signature, "already_handled": True},
        )
    return templates.TemplateResponse(
        request,
        "review_action.html",
        {"episode": episode, "action": action, "expires": expires,
         "signature": signature, "already_handled": False},
    )


@app.post("/api/review/{eid}/{action}")
def signed_review_action(
    eid: str,
    action: Literal["approve", "reject"],
    expires: int,
    signature: str,
    body: ReviewLinkAction,
    bg: BackgroundTasks,
):
    _verify_review_signature(eid, action, expires, signature)
    episode = _ep(eid)
    if action == "approve":
        if not store.transition(eid, "review", "approved"):
            raise HTTPException(
                status_code=409, detail="Episode is not awaiting review"
            )
        return {"status": "approved"}

    if body.note is None:
        raise HTTPException(
            status_code=422, detail="A reviewer note is required to reject"
        )
    _cap()
    if not store.transition(
        eid, "review", "rejected", reviewer_note=body.note
    ):
        raise HTTPException(
            status_code=409, detail="Episode is not awaiting review"
        )
    new_episode = store.create_episode(
        episode["series_id"],
        episode["number"],
        episode["attempt"] + 1,
        body.note,
    )
    bg.add_task(generate, episode["series_id"], new_episode["id"])
    return JSONResponse(
        status_code=202, content={"episode_id": new_episode["id"]}
    )


@app.get("/")
def index_page(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.get("/series/{sid}")
def series_page(request: Request, sid: str):
    return templates.TemplateResponse(request, "series.html", {"sid": sid})


@app.get("/episodes/{eid}")
def episode_page(request: Request, eid: str):
    return templates.TemplateResponse(
        request, "episode.html", {"eid": eid}
    )
