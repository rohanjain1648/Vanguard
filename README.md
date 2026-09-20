# Chief — a Personal AI Chief-of-Staff

Built for the **Nebius x NVIDIA Global AI Hackathon** (Personal AI Track).

Chief is an always-on assistant that watches your Gmail and Google Calendar
in the background, proactively flags what needs your attention with a
suggested action (and, where useful, an already-prepared draft reply), and
answers ad-hoc requests in a chat interface using memory of your stated
preferences. It never sends an email or finalizes a calendar action without
you telling it to.

## Why

Most "AI assistants" only react when you open a chat window. A real chief
of staff works *between* your check-ins — reading the inbox and calendar on
a schedule, deciding what actually matters, and having a draft ready when
you sit down. Chief is a small, honest attempt at that: single user, your
own Google account, your own data in one SQLite file you control end to end.

## How it works

- **Agent loop** — a hand-rolled tool-calling loop (no agent framework)
  against an NVIDIA open model served through **Nebius Token Factory**
  (OpenAI-compatible endpoint). See `app/agent/loop.py`.
- **Skills** — plain Python functions + JSON schema, e.g. `draft_reply`,
  `schedule_event`, `remember_fact`, `search_memory`, `flag_item`. See
  `app/skills/`.
- **Connectors** — the only code that talks to Gmail/Calendar, behind a
  small interface. See `app/connectors/`.
- **Memory** — durable facts (with embeddings for semantic recall) +
  rolling chat history, in SQLite — no external vector DB needed at
  single-user scale. See `app/memory.py`.
- **Background scheduler** — an APScheduler job runs the agent loop in
  "triage" mode every ~15 minutes, independent of whether the dashboard is
  open. See `app/scheduler.py`.
- **UI** — one FastAPI app serves a small dashboard (flagged items, with
  Accept/Dismiss) and a chat view. See `app/templates/`, `app/static/`.

Full design rationale: [`docs/superpowers/specs/2026-08-31-personal-ai-chief-of-staff-design.md`](docs/superpowers/specs/2026-08-31-personal-ai-chief-of-staff-design.md).

### Nebius & NVIDIA usage

- **Inference:** all chat/tool-calling and embedding calls go through
  **Nebius Token Factory**'s OpenAI-compatible API, running an **NVIDIA
  open-source model** (see `NEBIUS_CHAT_MODEL` / `NEBIUS_EMBEDDING_MODEL`
  in `.env.example` — confirm the exact current model slugs in the Token
  Factory catalog before first run).
- **Hosting:** the app itself is deployed on a small **Nebius AI Cloud**
  instance, so inference and hosting both run on Nebius.

## Setup

### Prerequisites
- Python 3.12+
- A Google Cloud project with the Gmail API and Calendar API enabled, and
  an OAuth 2.0 Client ID (type: Web application), with
  `http://localhost:8000/auth/google/callback` as an authorized redirect
  URI. Add yourself as a test user under the OAuth consent screen (Testing
  mode — no verification needed for a single-user demo).
- A Nebius Token Factory API key.

### Local run

```bash
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt

cp .env.example .env
# fill in .env: NEBIUS_API_KEY, GOOGLE_CLIENT_ID/SECRET, and a FERNET_KEY
# (generate one with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")

uvicorn app.main:app --reload
```

Open http://localhost:8000, click **Connect Google**, and authorize. The
dashboard starts populating on the next triage tick (~15 min, configurable
via `TRIAGE_INTERVAL_MINUTES`); the chat tab works immediately.

### Docker

```bash
docker build -t chief .
docker run --env-file .env -p 8000:8000 -v $(pwd)/data:/app/data chief
```

### Tests

```bash
pytest
```

## Known limitations

- SQLite is single-instance and not durable across redeploys — fine for a
  demo; a production version would move to Postgres.
- Single test user only; no multi-tenant auth.
- No mock/offline connector yet — the connector interface (`app/connectors/base.py`)
  is designed so one can be added later without touching the agent loop or
  skills.

## Feedback on Nebius / NVIDIA tooling

See [`NOTES.md`](NOTES.md) — kept as a running log during the build.

## License

MIT — see [`LICENSE`](LICENSE).
