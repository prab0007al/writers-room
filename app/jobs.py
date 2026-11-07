import logging
import threading

from . import store
from .agents import showrunner_bible
from .notifications import notify_review
from .pipeline import run_episode

_LOCK = threading.Lock()
_LOGGER = logging.getLogger(__name__)


def generate(series_id: str, episode_id: str) -> None:
    """Generate an episode while allowing only one job in this process at a time."""
    with _LOCK:
        try:
            episode = store.get_episode(episode_id)
            if episode is None:
                raise LookupError(f"Episode {episode_id!r} was not found")

            store.update_episode(episode_id, status="running", stage="starting")
            series = store.get_series(series_id)
            if series is None:
                raise LookupError(f"Series {series_id!r} was not found")

            if not series.get("bible"):
                store.update_episode(
                    episode_id, stage="writing the series bible"
                )
                bible = showrunner_bible(
                    series["synopsis"], series["language"], episode_id
                )
                store.save_bible(series_id, bible.model_dump())
                series = store.get_series(series_id)
                if series is None:
                    raise LookupError(
                        f"Series {series_id!r} disappeared after saving its bible"
                    )

            series["episodes"] = store.approved_episodes(
                series_id, before=episode["number"]
            )
            result = run_episode(
                series,
                episode["number"],
                episode_id,
                note=episode.get("note", ""),
                progress=lambda stage: store.update_episode(
                    episode_id, stage=stage
                ),
            )
            store.update_episode(
                episode_id,
                status="review",
                stage="done",
                error=None,
                **result,
            )
            notify_review(series, {**episode, "id": episode_id}, result)
        except Exception as error:
            _LOGGER.exception("Episode generation failed for %s", episode_id)
            try:
                store.update_episode(
                    episode_id,
                    status="failed",
                    stage="failed",
                    error=f"{type(error).__name__}: {error}"[:500],
                )
            except Exception:
                _LOGGER.exception(
                    "Could not persist failure status for episode %s", episode_id
                )
