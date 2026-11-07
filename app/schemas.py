from typing import Literal

import pydantic


class Character(pydantic.BaseModel):
    name: str
    role: str
    voice: str
    goal: str


class SeriesBible(pydantic.BaseModel):
    title: str
    premise: str
    tone: str
    characters: list[Character] = pydantic.Field(min_length=2, max_length=5)
    season_arc: str


class EpisodeBeats(pydantic.BaseModel):
    hook: str
    beats: list[str] = pydantic.Field(min_length=3, max_length=4)
    cliffhanger: str


class Script(pydantic.BaseModel):
    title: str
    text: str


class Scored(pydantic.BaseModel):
    score: int = pydantic.Field(ge=1, le=5)
    quote: str


class HookCritique(pydantic.BaseModel):
    hook_first_10s: Scored
    cliffhanger: Scored
    pacing: Scored
    dialogue_naturalness: Scored
    emotional_beat: Scored
    fixes: list[str]


class ContinuityIssue(pydantic.BaseModel):
    severity: Literal["minor", "major"]
    evidence: str
    conflicts_with: str


class ContinuityReport(pydantic.BaseModel):
    issues: list[ContinuityIssue]


class EpisodeSummary(pydantic.BaseModel):
    summary: str
    facts: list[str]