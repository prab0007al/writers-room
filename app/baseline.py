import os

from .llm import call_llm
from .prompts import CRAFT_RULES
from .schemas import Script

BASELINE_SYSTEM = f"""You are an experienced writer of vertical micro-dramas for Indian mobile audiences,
where viewers decide within 10 seconds whether to keep watching.
{CRAFT_RULES}"""


def run_baseline(synopsis: str, language: str, run_id: str) -> Script:
    model = os.getenv("MODEL_WRITER")
    if not model:
        raise RuntimeError("Set MODEL_WRITER in .env before generating a baseline script")

    user = f"Synopsis: {synopsis}\nLanguage: {language}\nWrite episode 1."
    return call_llm("baseline", BASELINE_SYSTEM, user, Script, model, run_id)