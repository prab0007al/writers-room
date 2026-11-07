import json
import logging
import os
from typing import Any
from urllib.request import Request, urlopen

from .review_links import create_review_url

_LOGGER = logging.getLogger(__name__)
_SCRIPT_LIMIT = 2500


def notify_review(
    series: dict[str, Any], episode: dict[str, Any], result: dict[str, Any]
) -> None:
    webhook = os.environ.get("SLACK_WEBHOOK_URL", "")
    if not webhook:
        return
    try:
        approve_url = create_review_url(episode["id"], "approve")
        reject_url = create_review_url(episode["id"], "reject")
        rounds = result.get("rounds", [])
        final_round = next(
            (
                round_data
                for round_data in rounds
                if round_data.get("round") == result.get("final_round")
            ),
            rounds[-1] if rounds else {},
        )
        hook = final_round.get("hook", {})
        score_keys = (
            "hook_first_10s",
            "cliffhanger",
            "pacing",
            "dialogue_naturalness",
            "emotional_beat",
        )
        scores = ", ".join(
            f"{key.replace('_', ' ')}: {hook[key]['score']}/5"
            for key in score_keys
            if key in hook
        )
        title = (series.get("bible") or {}).get("title") or "Untitled series"
        script = str(result.get("final_script", ""))
        if len(script) > _SCRIPT_LIMIT:
            script = script[:_SCRIPT_LIMIT] + "\n… (truncated; open review page)"
        text = (
            f"*Episode ready for review: {title}*\n"
            f"Episode {episode['number']} · attempt {episode['attempt']}\n"
            f"{scores or 'Scorecard unavailable'}\n\n"
            f"{script}\n\n"
            f"<{approve_url}|Approve> · <{reject_url}|Reject with a note>"
        )
        request = Request(
            webhook,
            data=json.dumps({"text": text}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=10) as response:
            response.read()
    except Exception as error:
        _LOGGER.warning(
            "Slack review notification failed (%s).", type(error).__name__
        )
