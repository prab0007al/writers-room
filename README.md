# Writers' Room

A prompt-driven writers' room for generating short, cliffhanger-led vertical drama scripts from a synopsis.

## Architecture

```mermaid
flowchart TD
    A[Synopsis and language] --> B[Baseline generator]
    A --> I[Showrunner: series bible]
    I --> J[Showrunner: episode beats]
    J --> K[Writer]
    K --> L[Hook Doctor and Continuity Checker]
    L -->|Revise, up to 2 times| K
    L --> M[Summarizer]
    M --> N[Series JSON storage]
    B --> C[LiteLLM wrapper]
    C --> D[Configured model provider]
    D --> C
    C --> E{Pydantic validation}
    E -->|Valid script| F[CLI output]
    E -->|Invalid response| G[Retry with validation feedback]
    G --> C
    C --> H[Attempt log: data/runs.jsonl]
```

## Quick start

Install dependencies with `pip install -r requirements.txt`, then configure `.env`:

```dotenv
GEMINI_API_KEY=your-key
MODEL_WRITER=gemini/your-model
```

Keep `.env` private; it is excluded by `.gitignore`.

```bash
python -m app.cli baseline "A bride discovers her husband's first wife is alive" --language hinglish
python -m app.cli new-series "Two rival chai stall owners secretly fall in love" --language english
python -m app.cli next-episode SERIES_ID
python -m app.cli stats
```

`new-series` prints the final script and a round-by-round critic scorecard, then saves the series under
`data/series/`. `next-episode` loads that series and supplies previous episode summaries and facts as memory.
The revision loop is capped at two revisions and ranks drafts by major continuity issues, 300–450-word
length, then critic craft score. It passes when there are no major issues and the draft is within that
length range; critic scores remain evaluation metrics rather than pass criteria.

## Baseline iteration notes

- The baseline and pipeline Writer share craft rules: aim for 440 words (350–450 allowed), exactly 4 short scenes, an immediate hook,
  natural dialogue, clear emotional beats, and a new cliffhanger reveal.
- Review generated scripts and record prompt changes here after evaluating them on the seed synopses.

## Pipeline agents

- **Showrunner:** creates a series bible and episode beat sheets.
- **Writer:** drafts and revises scripts using the bible, beats, and episode memory.
- **Hook Doctor:** scores five script qualities and proposes up to three concrete fixes.
- **Continuity Checker:** reports contradictions against the bible and previous episode memory.
- **Summarizer:** records the episode summary and facts needed by later episodes.

The critic uses `MODEL_CRITIC`; it can initially use the same provider/model as `MODEL_WRITER`.

## Results