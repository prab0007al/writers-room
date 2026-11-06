import json
import uuid

import typer
from rich import print

from .baseline import run_baseline
from .llm import LOG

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


if __name__ == "__main__":
    app()