import os

from .llm import call_llm
from .schemas import Script

BASELINE_SYSTEM = """You are an experienced writer of vertical micro-dramas for Indian mobile audiences,
where viewers decide within 10 seconds whether to keep watching.

Write episode 1 as a script of AT LEAST 350 words and at most 450 words, across 3-4 short scenes.
Scripts under 300 words are rejected. Do not rush the ending.
Requirements:
- Open with a hook in the first 2-3 lines: conflict, shock, or a question the viewer needs answered.
- Use natural, spoken dialogue in the requested language. Avoid exposition dumps.
- Use short scenes, clear emotional beats, and strong visual actions.
- End on a cliffhanger that forces the next episode. (a twist,
  a lie exposed, a new character), not a restatement of the premise.
Format: scene headings, action lines, then dialogue as NAME: line."""


def run_baseline(synopsis: str, language: str, run_id: str) -> Script:
    model = os.getenv("MODEL_WRITER")
    if not model:
        raise RuntimeError("Set MODEL_WRITER in .env before generating a baseline script")

    user = f"Synopsis: {synopsis}\nLanguage: {language}\nWrite episode 1."
    return call_llm("baseline", BASELINE_SYSTEM, user, Script, model, run_id)