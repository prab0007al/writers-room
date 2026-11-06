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