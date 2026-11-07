import os
from typing import TypedDict

from .llm import call_llm
from .prompts import (
    CONTINUITY,
    HOOK_DOCTOR,
    SHOWRUNNER_BEATS,
    SHOWRUNNER_BIBLE,
    SUMMARIZER,
    WRITER,
)
from .schemas import (
    ContinuityIssue,
    ContinuityReport,
    EpisodeBeats,
    EpisodeSummary,
    HookCritique,
    Script,
    SeriesBible,
)


class EpisodeMemory(TypedDict):
    ep: int
    cliffhanger: str
    summary: str
    facts: list[str]


def _configured_model(variable: str) -> str:
    model = os.getenv(variable)
    if not model:
        raise RuntimeError(f"Set {variable} in .env before running this agent")
    return model


def _note(note: str) -> str:
    return (
        f"\n\nReviewer feedback on the previous attempt (address it directly): {note}"
        if note
        else ""
    )


def _fmt_memory(memory: list[EpisodeMemory]) -> str:
    if not memory:
        return "None (this is episode 1)."
    return "\n".join(
        f"Episode {item['ep']}: {item['summary']}\n"
        f"  Ended on: {item.get('cliffhanger', 'n/a')}\n  Facts: "
        + "; ".join(item["facts"])
        for item in memory
    )


def showrunner_bible(synopsis: str, language: str, run_id: str) -> SeriesBible:
    user = f"Synopsis: {synopsis}\nLanguage: {language}"
    return call_llm(
        "showrunner_bible",
        SHOWRUNNER_BIBLE,
        user,
        SeriesBible,
        _configured_model("MODEL_WRITER"),
        run_id,
    )


def showrunner_beats(
    bible: SeriesBible,
    memory: list[EpisodeMemory],
    ep_no: int,
    run_id: str,
    note: str = "",
) -> EpisodeBeats:
    user = (
        f"Series bible:\n{bible.model_dump_json(indent=2)}\n\n"
        f"Previous episodes:\n{_fmt_memory(memory)}\n\nEpisode number: {ep_no}"
        + _note(note)
    )
    return call_llm(
        "showrunner_beats",
        SHOWRUNNER_BEATS,
        user,
        EpisodeBeats,
        _configured_model("MODEL_WRITER"),
        run_id,
    )


def writer(
    bible: SeriesBible,
    beats: EpisodeBeats,
    memory: list[EpisodeMemory],
    language: str,
    run_id: str,
    draft: Script | None = None,
    fixes: list[str] | None = None,
    issues: list[ContinuityIssue] | None = None,
    note: str = "",
) -> Script:
    user = (
        f"Language: {language}\n\nSeries bible:\n{bible.model_dump_json(indent=2)}\n\n"
        f"Previous episodes:\n{_fmt_memory(memory)}\n\n"
        f"Beat sheet:\n{beats.model_dump_json(indent=2)}"
        + _note(note)
    )
    agent = "writer"
    if draft is not None:
        agent = "writer_revise"
        continuity_fixes = [
            f"- CONTINUITY ({issue.severity}): {issue.evidence} contradicts "
            f"{issue.conflicts_with}"
            for issue in (issues or [])
        ]
        user += (
            f"\n\nYour previous draft:\n{draft.text}\n\n"
            "Fix these problems and keep everything else that works:\n"
            + "\n".join(f"- {fix}" for fix in (fixes or []))
            + "\n"
            + "\n".join(continuity_fixes)
        )
    return call_llm(
        agent,
        WRITER,
        user,
        Script,
        _configured_model("MODEL_WRITER"),
        run_id,
    )


def hook_doctor(script: Script, run_id: str) -> HookCritique:
    return call_llm(
        "hook_doctor",
        HOOK_DOCTOR,
        f"Script:\n{script.text}",
        HookCritique,
        _configured_model("MODEL_CRITIC"),
        run_id,
    )


def continuity(
    script: Script,
    bible: SeriesBible,
    memory: list[EpisodeMemory],
    run_id: str,
) -> ContinuityReport:
    user = (
        f"Series bible:\n{bible.model_dump_json(indent=2)}\n\n"
        f"Previous episodes:\n{_fmt_memory(memory)}\n\nScript:\n{script.text}"
    )
    return call_llm(
        "continuity",
        CONTINUITY,
        user,
        ContinuityReport,
        _configured_model("MODEL_CRITIC"),
        run_id,
    )


def summarize(script: Script, run_id: str) -> EpisodeSummary:
    return call_llm(
        "summarizer",
        SUMMARIZER,
        f"Script:\n{script.text}",
        EpisodeSummary,
        _configured_model("MODEL_CRITIC"),
        run_id,
    )


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def quotes_grounded(script: Script, critique: HookCritique) -> float:
    """Return the fraction of critic quotes that occur verbatim in the script."""
    scored_items = (
        critique.hook_first_10s,
        critique.cliffhanger,
        critique.pacing,
        critique.dialogue_naturalness,
        critique.emotional_beat,
    )
    normalized_script = _norm(script.text)
    return sum(
        bool(quote := _norm(item.quote)) and quote in normalized_script
        for item in scored_items
    ) / len(scored_items)
