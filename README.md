# Writers' Room

A prompt-driven writers' room for generating short, cliffhanger-led vertical drama scripts from a synopsis.

## Architecture

```mermaid
flowchart TD
    A[Browser or CLI] --> B[FastAPI API]
    B --> C[Serialized background job]
    C --> D[Showrunner, Writer, reviewers]
    D --> E[LiteLLM and configured provider]
    E --> D
    D --> F[MongoDB: series, episodes, review state]
    D --> G[MongoDB call log and local JSONL log]
    F --> B
    B --> A
    H[CLI baseline] --> E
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

## Day 3: API, MongoDB, and review UI

The web app uses FastAPI to serve the JSON API and browser pages. MongoDB Atlas stores series, episodes, review attempts, and LLM call logs. The original JSON-file store remains available to the CLI as `app/filestore.py`; the web API uses `app/store.py`.

### Run locally

Install the pinned dependencies and configure these values in a local, untracked `.env` file:

```dotenv
GEMINI_API_KEY=your-provider-key
MODEL_WRITER=gemini/your-model
MODEL_CRITIC=gemini/your-model
MONGODB_URI=your-atlas-connection-uri
MONGODB_DB=writers_room
ADMIN_KEY=generate-a-long-random-secret
MAX_EPISODES_PER_DAY=10
```

Never commit or share `.env`. Start the service with one worker:

```powershell
python -m pip install -r requirements.txt
python -m scripts.import_json
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Use **set admin key** before creating, approving, rejecting, or retrying episodes. The API key is stored in the browser's session storage. The OpenAPI interface is available at `/docs`.

### API routes

All reads are public in this prototype. Every `POST` route requires the `X-Admin-Key` header. The daily generation cap applies to episode creation, rejection/regeneration, and retries.

| Method | Route | Purpose | Access |
|---|---|---|---|
| `GET` | `/api/health` | Health check | Public |
| `GET` | `/api/series` | List series | Public |
| `GET` | `/api/series/{sid}` | Series bible and episode list | Public |
| `GET` | `/api/episodes/{eid}` | Episode status, script, scorecard, and draft history | Public |
| `POST` | `/api/series` | Create series and queue episode 1 | Admin key |
| `POST` | `/api/series/{sid}/episodes` | Queue the next episode after approval | Admin key |
| `POST` | `/api/episodes/{eid}/approve` | Approve the episode for use as future memory | Admin key |
| `POST` | `/api/episodes/{eid}/reject` | Reject and queue a new attempt with reviewer feedback | Admin key |
| `POST` | `/api/episodes/{eid}/retry` | Retry a failed generation | Admin key |
| `GET` | `/review/{eid}?action=...&expires=...&signature=...` | Open a signed review confirmation page; does not change state | Signed link |
| `POST` | `/api/review/{eid}/{action}` | Confirm a signed approval or rejection | Signed link |
| `GET` | `/` | Series creation and listing page | Public |
| `GET` | `/series/{sid}` | Series and episode page | Public |
| `GET` | `/episodes/{eid}` | Episode review page | Public |

### Generation and review decisions

- The synchronous PyMongo operations and pipeline run in normal FastAPI `def` handlers/background tasks, not `async def` handlers.
- A process-wide lock serializes generation because the provider throttle is not thread-safe. Run one Uvicorn worker; multiple processes would each have a separate lock.
- FastAPI background tasks are in-process, not a durable queue. At startup, queued or running episodes are marked failed so they can be retried after a restart. A restart can interrupt an active generation.
- Only approved episodes are included in continuity memory for later episodes. Approval uses an atomic MongoDB status transition, preventing duplicate approval.
- Rejecting an episode preserves its number and creates the next attempt with the reviewer's note. Failed attempts can be retried.
- `MAX_EPISODES_PER_DAY` is an application-level quota guard, not a distributed/atomic billing limit. Keep the admin key private.
- LLM call rows are written to `data/runs.jsonl` and MongoDB's `agent_calls` collection. If the MongoDB call-log insert fails, the local row is retained and a warning is emitted; local filesystem logs are not durable on ephemeral hosts.
- Imported Day 2 series and episodes are marked `legacy` and treated as approved for viewing and as established series memory. Exclude legacy records from Day 5 pipeline-cost comparisons.

## Day 4: Signed Slack review links

When `SLACK_WEBHOOK_URL` is configured, a completed episode is posted to Slack with its script, scorecard, and signed Approve and Reject links. Set these environment variables in `.env` locally and in the deployment platform's secret settings:

```dotenv
PUBLIC_BASE_URL=https://your-deployed-host
REVIEW_LINK_SECRET=at-least-32-random-characters
REVIEW_LINK_TTL_SECONDS=604800
SLACK_WEBHOOK_URL=your-private-slack-incoming-webhook
```

Generate `REVIEW_LINK_SECRET` with a cryptographically secure random generator. Keep it separate from `ADMIN_KEY`; do not commit or paste either secret into chat, Sheets, or Apps Script source.

The links are HMAC-signed for a specific episode, action, and expiration time. Opening a link displays a confirmation page and has no side effects; the reviewer must explicitly click the confirmation button. This avoids link-preview bots accidentally approving or rejecting an episode. Approval uses an atomic status transition; reuse after an action is rejected. Rejection requires a 3–500 character note, then queues the next attempt.

Invalid, expired, or cross-episode/action signatures return `401`. A signed review signature is not accepted as `X-Admin-Key` and cannot authorize series creation or next-episode API routes.

Slack delivery is best-effort: a webhook or link-configuration error is logged and does not change the episode's successful `review` status. Without `SLACK_WEBHOOK_URL`, no Slack notification is sent. Configure `PUBLIC_BASE_URL` as the externally reachable HTTPS origin before sending Slack links. For local-only testing, HTTP is allowed only on localhost/loopback.

### Google Sheets and Apps Script

The starter integration is in `scripts/apps_script.gs`. The sheet tab must be named `Episodes` and row 1 must contain these headers:

```text
synopsis | language | status | series_id | episode_id | script | review_url | error
```

The last two output headers also accept `final_script` instead of `script`, and `review_link` instead of `review_url`. In the bound Apps Script editor, paste the contents of `scripts/apps_script.gs` into `Code.gs` and save.

Run `configure()` from the Apps Script editor and enter the Render HTTPS origin and rotated admin key when prompted. The values are saved in the executing user's Apps Script User Properties, not in the sheet or source. Then run `setup()` and authorize the spreadsheet, external-request, and trigger permissions. Both the edit and timer handlers use a non-blocking script-wide lock, and the row is marked `submitting` before the API request to reduce duplicate submissions. It installs:

- an edit trigger that submits a row when its synopsis cell is edited and its status is blank;
- a one-minute timer that polls active episode rows, writes scripts/statuses back, and advances the row to a newly generated attempt after rejection or retry.

Set language to `hinglish`, `hindi`, or `english`; a blank language defaults to `hinglish`. Synopsis must be 20–800 characters. Clear a row's status and edit its synopsis cell again to resubmit after correcting an input/API error. The signed Slack links themselves do not require the Apps Script-held admin key.

### Free-tier deployment notes

- Atlas Free clusters are intended for learning and small-scale use. Current Atlas documentation says cluster storage is not configurable, only one Free cluster is allowed per project by default, and Free clusters do not support private endpoints. Confirm current account and cluster limits in Atlas before relying on them.
- Render Free web services spin down after 15 minutes without inbound traffic and can take about a minute to start again. Their filesystem is ephemeral; restarts, redeploys, and spin-down discard local changes. Keep application data in MongoDB, not local files.
- Render documents 750 Free instance hours per workspace per calendar month; free instances have usage and feature limits and are not intended for production.

References: [Atlas Free cluster limitations](https://www.mongodb.com/docs/atlas/reference/free-shared-limitations/) · [Render free services](https://render.com/docs/free)

### Day 3 verification

Run the offline suite with:

```powershell
python -m pytest -q
```

The tests use `mongomock` and fake generation calls; they do not require Atlas or make live LLM requests.