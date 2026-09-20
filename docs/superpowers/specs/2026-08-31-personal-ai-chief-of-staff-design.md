# Personal AI Chief-of-Staff — Design Spec

**Date:** 2026-08-31
**Event:** Nebius x NVIDIA Global AI Hackathon — Personal AI Track
**Author:** Rohan Jain (solo), drafted with Claude
**Status:** Approved for implementation planning

## 1. Problem & Goal

Build an always-on, private assistant that triages a user's inbox and
calendar, remembers durable preferences about them, and can act on
ad-hoc requests — while keeping data under the user's control. Entry
is the Personal AI Track of the Nebius x NVIDIA Global AI Hackathon.
Build window: solo, one weekend.

**Flagship demo scenario:** the "daily chief of staff." The assistant
watches Gmail + Google Calendar in the background, proactively flags
what needs attention with a suggested action already drafted, and
answers ad-hoc requests ("clear my afternoon," "who do I still owe a
reply to") using memory of the user's stated preferences.

**Track requirement:** must run on Nebius Token Factory or Nebius AI
Cloud, using at least one NVIDIA open-source model.

## 2. Non-Goals (explicit scope cuts for the weekend)

- No multi-tenant auth / multi-user support. Single test user only.
- No mobile app. Web only.
- No auto-send of emails or auto-finalized calendar invites — the
  agent proposes, the human confirms, always.
- No production-grade datastore (Postgres, managed vector DB). SQLite
  is sufficient at single-user scale and keeps the weekend focused.
- No mock/offline connector built now — but the connector interface
  is designed so one can be added later without touching the agent
  loop or skills.

## 3. Architecture Overview

Single FastAPI service (monolith) — one codebase, one deploy target.
Five components, each independently understandable and each talking
only to its declared neighbors:

```
Browser (dashboard + chat, single-page, Jinja2/vanilla JS + Tailwind CDN)
        │ HTTP + SSE
FastAPI service
  ├─ Agent Loop        — reasoning core; talks to Token Factory + Tool Registry
  ├─ Tool/Skill Registry — typed functions the model can call; talks to Connectors + Memory
  ├─ Connectors        — Gmail/Calendar API wrappers behind a small interface
  ├─ Memory            — SQLite: durable facts (+ embeddings), chat history, triage queue
  └─ Background Scheduler — APScheduler job, ~15 min tick, runs Agent Loop in "triage" mode
        │ OAuth2
Google Gmail + Calendar

Inference: Nebius Token Factory (OpenAI-compatible endpoint), an NVIDIA
           Nemotron open model — exact model slug confirmed from the
           current Token Factory catalog at build time.
Hosting:   FastAPI service deployed on a small Nebius AI Cloud CPU
           instance — inference and hosting both on Nebius.
```

## 4. Agent Loop & Data Flow

Two entry points drive one shared loop function, differing only in
prompt and how the final output is consumed:

- **User-initiated (chat):** user message → one loop pass → streamed
  reply (SSE).
- **Scheduler-initiated (triage):** synthetic "check what's new"
  prompt → one loop pass per connector with new items → structured
  result written to `triage_items` (no live user to reply to).

Loop:

```
1. Fetch relevant memory:
   - recent conversation turns (chat mode only, last N)
   - top-k semantically similar facts (embed query, cosine-search memory_facts)
2. Build messages = [system prompt + persona + retrieved facts] + [history] + [new input]
3. Call Token Factory chat.completions with tools=<registry schema>
4. If response has tool_calls: execute each, append tool results as messages, go to 3
   (capped at ~6 iterations to prevent runaway loops)
5. Return final message.
   - Chat mode: plain text/markdown reply.
   - Triage mode: the model's final step MUST be a `flag_item(...)` tool
     call per actionable thing found — forces structured, directly
     insertable output instead of prose that would need re-parsing.
```

**Error handling:**
- Token Factory call fails/times out → retry once with backoff, then
  surface a clear error (chat: inline error bubble; triage: skip this
  cycle, log, retry next tick — never crash the scheduler).
- A tool call throws (e.g. Google API 401 from an expired token) →
  caught and turned into a tool-result error message the model can see
  and react to (e.g. tell the user calendar access needs
  re-authorizing) rather than the request dying silently. OAuth
  refresh is attempted transparently first.

## 5. Memory Design

No external vector DB — single-user, low-thousands-of-rows scale makes
brute-force cosine similarity in Python (numpy) fast enough, and
removes an entire dependency from the weekend's risk surface.

**`memory_facts`** — durable, explicit knowledge about the user:
`id | text | embedding (float32 blob) | source (chat|triage|manual) | created_at`.
Written only via the `remember_fact(text)` tool — the model decides
what's worth remembering (e.g. "no meetings before 10am"), never a
blind log of everything. Retrieved via `search_memory(query, k)`:
embed the query with the Token Factory embedding model, rank stored
vectors by cosine similarity.

**`conversations`** — rolling per-session chat history for short-term
continuity: `id | session_id | role | content | created_at`. Only the
last N turns are included verbatim in prompts; nothing older is
auto-recalled — persistence past a session is `memory_facts`' job
only, keeping "memory" == durable facts, not transcript replay.

**`triage_items`** — the scheduler's output queue, read by the
dashboard: `id | created_at | subject | reason | suggested_action |
draft_ref | status(pending|actioned|dismissed)`.

**Privacy:** everything lives in one SQLite file the user owns. OAuth
tokens stored encrypted (Fernet, key from env var) in a `credentials`
table. A `DELETE /memory/{id}` and a "forget everything" endpoint give
the user real erasure, not just a policy statement.

## 6. Skills (Tool Registry) & Connectors

Skills are plain Python functions + a JSON schema, registered in one
place (`skills/registry.py`) — no agent framework, adding a skill is
"write function, add schema."

| Skill | Backed by | Purpose |
|---|---|---|
| `list_new_emails(since)` | GmailConnector | pull unread/recent messages |
| `summarize_thread(thread_id)` | GmailConnector | condense a long thread |
| `draft_reply(thread_id, body)` | GmailConnector | create a Gmail draft (never auto-send) |
| `list_upcoming_events(range)` | CalendarConnector | pull today/this-week's events |
| `find_free_slot(duration, range)` | CalendarConnector | compute open time |
| `schedule_event(title, time, attendees)` | CalendarConnector | create a calendar event |
| `create_task(text, due?)` | local `tasks` table | lightweight todo |
| `remember_fact(text)` | Memory | persist a durable preference/fact |
| `search_memory(query, k)` | Memory | recall relevant facts |
| `flag_item(subject, reason, suggested_action, draft_ref?)` | `triage_items` | triage-mode structured output |

Connectors are the **only** code that talks to Google, behind a small
interface:

```python
class GmailConnector:
    def list_new_messages(self, since: datetime) -> list[Message]: ...
    def create_draft(self, thread_id: str, body: str) -> str: ...

class CalendarConnector:
    def list_events(self, start: datetime, end: datetime) -> list[Event]: ...
    def create_event(self, title, start, end, attendees) -> str: ...
```

Skills call connectors, never Google APIs directly — this seam is
where a future `MockConnector` (tests, offline demo fallback) plugs in
without touching the agent loop or skills.

**Safety default:** drafts and events are created but never
sent/finalized without explicit user confirmation in the UI.

## 7. Background Scheduler ("always-on")

APScheduler `AsyncIOScheduler` in-process, one job every ~15 min:

```python
async def triage_job():
    for connector in [gmail, calendar]:
        new_items = connector.list_new_since(last_run)
        if new_items:
            await run_agent_loop(mode="triage", context=new_items)
    update last_run checkpoint
```

Idempotent via a `last_run` checkpoint row — a missed or double tick
doesn't reprocess or duplicate flagged items. This is what makes
"always-on" real: the assistant works between visits, not only when
the chat is open.

## 8. UI

One single-page app, two views, served by the same FastAPI process
(Jinja2/vanilla JS + Tailwind CDN — no separate frontend build):

- **Dashboard** (default): `triage_items` list, pending-first, each
  with subject/reason/suggested action and Accept / Edit / Dismiss.
  Polls `GET /triage?status=pending` every ~30s (plain `setInterval`
  fetch — no websockets needed at this scale).
- **Chat**: free-form ask box, streamed reply via SSE from `/chat`.

## 9. Deployment

- Single Dockerfile, one FastAPI process, SQLite file on a mounted
  volume.
- Hosted on a small Nebius AI Cloud CPU instance.
- Secrets via `.env` (never committed): `NEBIUS_API_KEY`,
  `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `FERNET_KEY`. An
  `.env.example` documents required vars.
- Google OAuth consent screen in "Testing" mode with the builder's own
  account whitelisted — no verification review needed for a
  single-user hackathon demo.

## 10. Submission Deliverables Mapping

| Requirement | How it's satisfied |
|---|---|
| Runs on Token Factory/AI Cloud + NVIDIA open model | Nemotron via Token Factory (confirm exact model slug from the current catalog at build time) |
| Working demo URL | Nebius AI Cloud-hosted instance |
| Public repo, OSS license, README | MIT license header at top of repo; README with setup instructions + "how NVIDIA/Nebius were used" section |
| 3-min demo video | (1) dashboard with 2-3 real triaged items + drafts already prepared unprompted, (2) chat request "clear my afternoon" → calendar check + reschedule proposal, (3) a `remember_fact` moment and the assistant applying it later — narrate Token Factory + Nemotron usage throughout |
| Project description | Drawn from README's why/how section |
| Feedback on Nebius/NVIDIA tooling | Running `NOTES.md` kept during the build, honest notes as they come up |

## 11. Known Limitations (stated up front, not hidden)

- SQLite is single-instance and non-durable across redeploys — fine
  for a demo; production would move to Postgres.
- Single test user only; multi-tenant OAuth is future work.
- No mock/offline connector built now; the interface supports adding
  one later without a rewrite.

## 12. Testing Strategy

- Unit tests for skills (mock connector/memory calls, assert schema
  shape) and for memory retrieval (known facts → expected top-k).
- Integration test for the agent loop against a stubbed Token Factory
  response (tool call → tool result → final answer), so the loop's
  control flow is verified without hitting the real API in CI.
- Manual end-to-end pass against real Gmail/Calendar test data before
  recording the demo video.

## 13. Build Sequencing (solo, one weekend)

**Day 1 — foundation & connectors**
1. Repo scaffold, FastAPI skeleton, SQLite schema/migrations.
2. Google OAuth flow (consent screen, token storage encrypted).
3. GmailConnector + CalendarConnector, minimal manual smoke test.
4. Token Factory client wired up (chat + embeddings), confirm exact
   Nemotron model slug.

**Day 2 — agent, memory, scheduler, UI, deploy**
5. Skill registry + agent loop (chat mode first, manually tested).
6. Memory tables + `remember_fact`/`search_memory`.
7. Triage mode + `flag_item` + APScheduler job.
8. Dashboard + chat UI (single-page, polling/SSE).
9. Dockerfile, deploy to Nebius AI Cloud instance, seed with real data.
10. Record demo video, write README, tag license, final smoke test on
    the deployed URL.

## 14. Risks & Mitigations

- **Model/tool-calling quirks with Nemotron** (untested at design time)
  → validate the exact model's function-calling behavior early on Day
  1, before building the rest of the loop around assumptions.
- **Google OAuth setup friction** → do this first on Day 1; it's the
  dependency most likely to have unexpected delays (consent screen
  config, scope approval).
- **Running out of weekend before deploy** → deploy skeleton (Dockerfile
  + hosting) is validated with a "hello world" FastAPI app *before*
  Day 2 ends, not left until the last hour.
