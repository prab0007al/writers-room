# Writers' Room

A prompt-driven baseline for generating short, cliffhanger-led vertical drama scripts from a synopsis.

## Architecture

```mermaid
flowchart TD
    A[Synopsis and language] --> B[Baseline generator]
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
python -m app.cli stats
```

## Baseline iteration notes

- Initial prompt targets 300–450 words, an immediate hook, natural dialogue, short scenes, and a cliffhanger.
- Review generated scripts and record prompt changes here after evaluating them on the seed synopses.

## Results