from pathlib import Path
import uuid

from app.agents import continuity, hook_doctor, quotes_grounded, summarize
from app.schemas import Script, SeriesBible

script = Script(
    title="Fixture",
    text=Path("eval/fixtures/sample_script.txt").read_text(encoding="utf-8"),
)
bible = SeriesBible.model_validate_json(
    Path("eval/fixtures/sample_bible.json").read_text(encoding="utf-8")
)
run_id = uuid.uuid4().hex[:8]

critique = hook_doctor(script, run_id)
print("Hook critique:")
print(critique.model_dump_json(indent=2))
print("Quotes grounded:", quotes_grounded(script, critique))

memory = [{
    "ep": 1,
    "summary": "Maya has never met Raghav before this night.",
    "facts": ["Maya has never met Raghav before this night."]
}]

report = continuity(script, bible, memory, run_id)
print("Continuity report:")
print(report.model_dump_json(indent=2))

summary = summarize(script, run_id)
print("Episode summary:")
print(summary.model_dump_json(indent=2))