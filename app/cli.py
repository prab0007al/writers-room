import json
import uuid

import typer
from rich import print
from rich.table import Table

from .agents import showrunner_bible
from .baseline import run_baseline
from .llm import LOG
from .pipeline import run_episode
from .filestore import load, save

app = typer.Typer()


@app.command()
def baseline(synopsis: str, language: str = "hinglish") -> None:
    """Generate episode 1 with the single-prompt baseline."""
    run_id = uuid.uuid4().hex[:8]
    script = run_baseline(synopsis, language, run_id)
    print(f"[bold]{script.title}[/bold]\n\n{script.text}")
    print(f"\n[dim]run_id={run_id}  words={len(script.text.split())}[/dim]")


@app.command()
def stats() -> None:
    """Show totals from the call log."""
    if not LOG.exists():
        print(f"No call log found at {LOG}; run a baseline first.")
        return

    rows = [
        json.loads(line)
        for line in LOG.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    print(
        f"calls={len(rows)}  "
        f"in_tokens={sum(row['input_tokens'] for row in rows)}  "
        f"out_tokens={sum(row['output_tokens'] for row in rows)}  "
        f"est_cost=${sum(row['est_cost_usd'] for row in rows):.4f}  "
        f"invalid={sum(not row['valid_json'] for row in rows)}"
    )


def _show(episode: dict[str, object]) -> None:
    print(
        f"\n[bold]FINAL SCRIPT (episode {episode['number']})[/bold]\n\n"
        f"{episode['final_script']}\n"
    )
    table = Table(
        "round",
        "words",
        "hook",
        "cliff",
        "pacing",
        "dialogue",
        "emotion",
        "major issues",
        "quotes ok",
        "selected",
    )
    for round_result in episode["rounds"]:
        hook = round_result["hook"]
        continuity_report = round_result["continuity"]
        table.add_row(
            str(round_result["round"]),
            str(round_result["words"]),
            str(hook["hook_first_10s"]["score"]),
            str(hook["cliffhanger"]["score"]),
            str(hook["pacing"]["score"]),
            str(hook["dialogue_naturalness"]["score"]),
            str(hook["emotional_beat"]["score"]),
            str(
                sum(
                    issue["severity"] == "major"
                    for issue in continuity_report["issues"]
                )
            ),
            f"{round_result['quotes_grounded']:.0%}",
            (
                "yes"
                if round_result["round"] == episode.get("final_round")
                else ""
            ),
        )
    print(table)
    print(f"[dim]passed={episode['passed']}  run_id={episode['run_id']}[/dim]")


@app.command("new-series")
def new_series(synopsis: str, language: str = "hinglish") -> None:
    """Create a series bible and generate episode 1 through the full pipeline."""
    series_id = uuid.uuid4().hex[:8]
    bible = showrunner_bible(synopsis, language, series_id)
    series: dict[str, object] = {
        "id": series_id,
        "synopsis": synopsis,
        "language": language,
        "bible": bible.model_dump(),
        "episodes": [],
    }
    episodes = series["episodes"]
    if not isinstance(episodes, list):
        raise TypeError("New series episodes must be a list")
    episodes.append(run_episode(series, 1, series_id))
    save(series)
    print(f"[bold]{bible.title}[/bold]  series_id={series_id}")
    _show(episodes[-1])


@app.command("next-episode")
def next_episode(series_id: str) -> None:
    """Generate the next episode of an existing series using its prior summaries."""
    series = load(series_id)
    episodes = series.get("episodes")
    if not isinstance(episodes, list):
        raise ValueError(f"Stored series {series_id!r} has no valid episode list")
    episode = run_episode(series, len(episodes) + 1, series_id)
    episodes.append(episode)
    save(series)
    _show(episode)


if __name__ == "__main__":
    app()