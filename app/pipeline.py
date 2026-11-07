from typing import Any, Callable, cast

from .agents import (
    EpisodeMemory,
    continuity,
    hook_doctor,
    quotes_grounded,
    showrunner_beats,
    summarize,
    writer,
)
from .schemas import ContinuityReport, HookCritique, Script, SeriesBible

MAX_REVISIONS = 2


def _rank(
    hook: HookCritique, report: ContinuityReport, words: int
) -> tuple[int, int, int]:
    major_issues = sum(issue.severity == "major" for issue in report.issues)
    off_length = 0 if 300 <= words <= 450 else 1
    craft_score = sum(
        score.score
        for score in (
            hook.hook_first_10s,
            hook.cliffhanger,
            hook.pacing,
            hook.dialogue_naturalness,
            hook.emotional_beat,
        )
    )
    return major_issues, off_length, -craft_score


def _passes(rank: tuple[int, int, int]) -> bool:
    return rank[0] == 0 and rank[1] == 0


def run_episode(
    series: dict[str, Any],
    ep_no: int,
    run_id: str,
    note: str = "",
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    say = progress or (lambda stage: None)
    bible = SeriesBible.model_validate(series["bible"])
    memory: list[EpisodeMemory] = [
        {
            "ep": episode["number"],
            "cliffhanger": episode["beats"]["cliffhanger"],
            "summary": episode["summary"]["summary"],
            "facts": episode["summary"]["facts"],
        }
        for episode in series["episodes"]
    ]
    language = cast(str, series["language"])

    say("planning the episode")
    beats = showrunner_beats(bible, memory, ep_no, run_id, note=note)
    say("writing the first draft")
    draft = writer(bible, beats, memory, language, run_id, note=note)

    rounds: list[dict[str, Any]] = []
    best: tuple[tuple[int, int, int], Script, int] | None = None
    for revision in range(MAX_REVISIONS + 1):
        say(f"reviewing draft {revision + 1}")
        hook = hook_doctor(draft, run_id)
        report = continuity(draft, bible, memory, run_id)
        words = len(draft.text.split())
        rank = _rank(hook, report, words)
        rounds.append(
            {
                "round": revision,
                "draft": draft.text,
                "words": words,
                "hook": hook.model_dump(),
                "continuity": report.model_dump(),
                "quotes_grounded": quotes_grounded(draft, hook),
            }
        )
        if best is None or rank < best[0]:
            best = (rank, draft, revision)
        if _passes(rank) or revision == MAX_REVISIONS:
            break

        fixes = hook.fixes[:3]
        if words > 450:
            fixes.append(
                f"LENGTH: the draft is {words} words; the maximum is 450. "
                f"Cut at least {words - 450} words from the least important "
                "dialogue and action. Keep the cliffhanger."
            )
        elif words < 300:
            fixes.append(
                f"LENGTH: the draft is {words} words; it needs at least 350. "
                "Expand the middle scenes."
            )
        say("revising the draft")
        draft = writer(
            bible,
            beats,
            memory,
            language,
            run_id,
            draft=draft,
            fixes=fixes,
            issues=report.issues,
            note=note,
        )

    if best is None:
        raise RuntimeError("Episode generation ended without a reviewed draft")

    rank, final_draft, final_round = best
    say("summarizing for series memory")
    summary = summarize(final_draft, run_id)
    return {
        "number": ep_no,
        "run_id": run_id,
        "beats": beats.model_dump(),
        "final_script": final_draft.text,
        "final_round": final_round,
        "rounds": rounds,
        "passed": _passes(rank),
        "summary": summary.model_dump(),
    }
